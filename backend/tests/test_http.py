import os
import secrets
from datetime import datetime, timedelta
from uuid import uuid4

import httpx
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import delete, insert, select

from app.db import accounts, engine, events, receipts, sessions, sources, users
from app.domain import CATEGORIES, DAY, WEEK
from app.inference import current_run, model_path, pipeline_for
from app.security import digest
from app.train import FEATURES, collect, evaluate

BASE = os.environ.get("API_URL", "http://backend:8000/api/v1")
CSRF = {"X-Activation-Request": "1"}


def login(client, role):
    return client.post("/auth/login", headers=CSRF, json={
        "login": role, "password": os.environ[f"{role.upper()}_PASSWORD"],
    })


@pytest.fixture
def analyst():
    with httpx.Client(base_url=BASE, timeout=30, headers=CSRF) as client:
        assert login(client, "analyst").status_code == 200
        yield client
        client.post("/auth/logout", json={})


@pytest.fixture
def source():
    key = secrets.token_hex(24)
    prefix = f"check-{uuid4().hex[:12]}"
    with engine.begin() as conn:
        source_id = conn.scalar(insert(sources).values(name=prefix, key_hash=digest(key), historical=True)
                                .returning(sources.c.id))
    try:
        yield source_id, prefix, key
    finally:
        with engine.begin() as conn:
            conn.execute(delete(events).where(events.c.source_id == source_id))
            conn.execute(delete(users).where(users.c.source_id == source_id))
            conn.execute(delete(receipts).where(receipts.c.source_id == source_id))
            conn.execute(delete(sources).where(sources.c.id == source_id))


def test_authentication_roles_csrf_and_logout():
    with httpx.Client(base_url=BASE, timeout=30) as client:
        assert client.get("/auth/me").status_code == 401
        assert client.post("/auth/login", json={"login": "analyst", "password": "invalid"}).status_code == 403
        assert client.post("/auth/login", headers=CSRF,
                           json={"login": "analyst", "password": "invalid"}).status_code == 401
        response = login(client, "analyst")
        assert response.status_code == 200 and response.json()["role"] == "ANALYST"
        assert "HttpOnly" in response.headers["Set-Cookie"]
        assert "password_hash" not in response.json()
        assert client.get("/admin/accounts").status_code == 403
        assert client.post("/predictions", json={}).status_code == 403
        cookie = client.cookies.get("activation_session")
        assert client.post("/auth/logout", headers=CSRF, json={}).status_code == 200
        assert client.get("/auth/me", headers={"Cookie": f"activation_session={cookie}"}).status_code == 401


def test_admin_create_deactivate_and_last_admin():
    name = f"check-{uuid4().hex[:12]}"
    credentials = dict(login=name, password=secrets.token_urlsafe(24))
    try:
        with httpx.Client(base_url=BASE, timeout=30, headers=CSRF) as client:
            response = login(client, "admin")
            assert response.status_code == 200
            assert client.post(f"/admin/accounts/{response.json()['id']}/deactivate", json={}).status_code == 409
            assert client.get("/admin/sources").status_code == 200
            result = client.post("/admin/accounts", json={**credentials, "role": "ANALYST"})
            assert result.status_code == 201
            assert "password_hash" not in result.json()
            assert client.post("/admin/accounts", json=credentials).status_code == 409
            with httpx.Client(base_url=BASE, timeout=30, headers=CSRF) as created:
                assert created.post("/auth/login", json=credentials).status_code == 200
                account_id = result.json()["id"]
                assert client.post(f"/admin/accounts/{account_id}/deactivate", json={}).status_code == 200
                assert created.get("/auth/me").status_code == 401
                assert created.post("/auth/login", json=credentials).status_code == 401
            client.post("/auth/logout", json={})
    finally:
        with engine.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.account_id.in_(select(accounts.c.id).where(accounts.c.login == name))))
            conn.execute(delete(accounts).where(accounts.c.login == name))


def test_event_ingestion_postgres_and_manual_funnel(analyst, source):
    source_id, prefix, key = source
    start = datetime.fromisoformat(os.environ["OBSERVATION"]) - DAY * 90
    segment = {field: values[-1] for field, values in CATEGORIES.items()}

    def event(user, seq, kind, elapsed, properties=None):
        timestamp = (start + elapsed).isoformat()
        return dict(external_id=f"{prefix}-{user}", external_event_id=f"{prefix}-{user}-{seq}", event_type=kind,
                    occurred_at=timestamp, source_available_at=timestamp, properties=properties or {})

    registration = event(1, 0, "registration", timedelta(), segment)
    payload = [registration, registration, dict(registration, properties={}),
               event(1, 9, "first_login", -DAY), event(3, 0, "page_view", DAY),
               dict(registration, event_type="incorrect"),
               event(1, 1, "profile_saved", DAY), event(1, 2, "first_login", DAY * 2),
               event(1, 3, "profile_saved", DAY * 3), event(1, 4, "interests_selected", DAY * 4),
               event(1, 5, "collection_received", WEEK, {"tender_count": 2}),
               event(2, 0, "registration", timedelta(), segment), event(2, 1, "first_login", DAY),
               event(2, 2, "collection_received", DAY * 2, {"tender_count": 1}),
               event(2, 3, "profile_saved", DAY * 3), event(2, 4, "interests_selected", DAY * 4),
               event(2, 5, "collection_received", DAY * 5, {"tender_count": 0}),
               event(2, 6, "collection_received", WEEK + timedelta(seconds=1), {"tender_count": 2})]
    assert analyst.post("/events/batch", json={"events": payload}).status_code == 401
    assert analyst.post("/events/batch", headers={"X-Source-Key": key}, json={"events": payload * 40}).status_code == 422
    response = analyst.post("/events/batch", headers={"X-Source-Key": key}, json={"events": payload})
    assert response.status_code == 200
    assert response.json() == dict(accepted=11, duplicate=1, rejected=6, reasons={
        "event_id_conflict": 1, "before_registration": 1, "unknown_registration": 1, "invalid_schema": 1,
        "missing_collection_prerequisites": 1, "empty_collection": 1,
    })
    listed = analyst.get("/events", params={"q": prefix, "source_id": source_id}).json()
    assert listed["total"] == 11
    with engine.connect() as conn:
        stored = conn.execute(select(events).where(events.c.source_id == source_id)).mappings().all()
    assert len(stored) == 11
    assert all(row["received_at"] > row["source_available_at"] for row in stored)
    filters = dict(date_from=start.date(), date_to=start.date(), **segment)
    result = analyst.get("/analytics/funnel", params=filters).json()
    assert result["registered"] == 2 and result["activated"] == 1 and result["conversion"] == .5
    assert [row["count"] for row in result["funnel"]] == [2, 2, 2, 1]
    assert analyst.get("/analytics/funnel", params=dict(filters, device_type="desktop")).json()["conversion"] is None
    assert analyst.get("/analytics/funnel", params=dict(filters, date_to=start.date() - DAY)).status_code == 422


def test_saved_pipeline_matches_single_and_batch_and_reuses_result(analyst):
    report = analyst.get("/models/metrics").json()
    assert analyst.get("/models/current").json()["ready"]
    page = analyst.get("/service-users", params={"state": "eligible"}).json()
    user = page["items"][0]
    detail = analyst.get(f"/service-users/{user['id']}").json()
    body = {"ids": [user["id"]], "mode": "demo"}
    response = analyst.post("/predictions", json=body)
    assert response.status_code == 200
    row = response.json()["items"][0]
    assert row["as_of"] == detail["cutoff"]
    assert row["feature_snapshot"] == detail["features"]
    with engine.connect() as conn:
        model = pipeline_for(current_run(conn))
    expected = model.predict_proba(pd.DataFrame([detail["features"]]))[0, 1]
    assert 0 <= row["activation_score"] <= 1
    assert row["activation_score"] == pytest.approx(expected, abs=1e-12)
    assert row["model_run_id"] == report["version"]
    again = analyst.post("/predictions", json=body).json()
    assert again["created"] == 0 and again["reused"] == 1 and again["items"][0]["id"] == row["id"]
    batch = analyst.post("/predictions", json={"ids": [item["id"] for item in page["items"][:4]]}).json()
    assert len(batch["items"]) == 4
    assert analyst.get("/predictions").json()["total"] >= 4
    unfamiliar = dict(detail["features"], device_type="new_device")
    assert 0 <= model.predict_proba(pd.DataFrame([unfamiliar]))[0, 1] <= 1
    early = analyst.get("/service-users", params={"state": "closed"}).json()["items"][0]
    excluded = analyst.post("/predictions", json={"ids": [early["id"]]}).json()
    assert excluded["items"] == [] and excluded["excluded"] == {"closed": 1}
    historical = analyst.post("/predictions", json={"ids": [early["id"]], "mode": "historical"}).json()
    assert historical["items"][0]["mode"] == "historical"


def test_reproducibility_of_saved_dataset_and_scores_without_training():
    with engine.connect() as conn:
        run = current_run(conn)
    pipeline = pipeline_for(run)
    dataset = pd.read_csv(model_path(run).with_name("dataset.csv"))
    assert not dataset.user_id.duplicated().any()
    calculated = collect(run["observation"]).sort_values("user_id").reset_index(drop=True)
    artifact = dataset.sort_values("user_id").reset_index(drop=True)
    pd.testing.assert_frame_equal(calculated[FEATURES + ["user_id", "label"]],
                                  artifact[FEATURES + ["user_id", "label"]], check_dtype=False)
    test = dataset[dataset["split"] == "test"]
    p = pipeline.predict_proba(test[FEATURES])[:, 1]
    actual = evaluate(test.label, p)
    saved = run["report"]["metrics"]["test"]["MLP"]
    assert actual["confusion"] == saved["confusion"]
    assert actual["roc_auc"] == pytest.approx(saved["roc_auc"])
    np.testing.assert_array_equal(p, pipeline_for(run).predict_proba(test[FEATURES])[:, 1])




def test_explanatory_totals_are_consistent(analyst):
    overview = analyst.get("/analytics/overview").json()
    summary = analyst.get("/predictions/summary").json()
    report = analyst.get("/models/metrics").json()
    population = analyst.get("/models/experiment-population").json()
    assert overview["event_count"] >= overview["registered"] > 0
    assert summary["observation"] == overview["observation"]
    assert summary["calculated"] == sum(summary["risks"].values()) <= summary["eligible"]
    assert summary["calculated"] >= overview["high"]
    assert population["eligible"] == report["eligible_rows"]
    excluded = sum(population.get(key, 0) for key in ("immature", "early_activation", "registration_unavailable"))
    assert population["total"] == population["eligible"] + excluded
    for before, after in zip(overview["funnel"], overview["funnel"][1:]):
        assert before["not_reached_next"] == before["count"] - after["count"]


def test_workspace_clock_combines_history_and_interactive_events(analyst, source):
    from app.demo_clock import clock_shift
    from app.domain import now
    from sqlalchemy import update

    source_id, prefix, key = source
    with engine.begin() as conn:
        conn.execute(update(sources).where(sources.c.id == source_id).values(historical=False))

    def get(path, **filters):
        response = analyst.get(path, params={"mode": "workspace", **filters})
        response.raise_for_status()
        return response.json()

    baseline = get("/analytics/overview")
    instant = now()
    segment = {field: values[0] for field, values in CATEGORIES.items()}

    def event(kind, identifier):
        return dict(external_event_id=f"{prefix}-{identifier}", external_id=prefix, event_type=kind,
                    occurred_at=instant.isoformat(), properties=segment if kind == "registration" else {})

    response = analyst.post("/events/batch", headers={"X-Source-Key": key},
                            json={"events": [event("registration", "registration"), event("first_login", "login")]})
    assert response.json()["accepted"] == 2
    merged = get("/analytics/overview")
    assert merged["registered"] == baseline["registered"] + 1
    assert merged["event_count"] == baseline["event_count"] + 2
    user = get("/service-users", q=prefix)["items"][0]
    detail = get(f"/service-users/{user['id']}")
    assert detail["prediction_state"] == "waiting"
    assert detail["features"] is None
    journal = get("/events", q=prefix)["items"]
    assert len(journal) == 2
    assert all(datetime.fromisoformat(row["occurred_at"]) == instant - clock_shift() for row in journal)
    actual_journal = get("/events", q=prefix, clock="actual")["items"]
    assert [row["id"] for row in actual_journal] == [row["id"] for row in journal]
    assert all(datetime.fromisoformat(row["occurred_at"]) == instant for row in actual_journal)
    reply = analyst.post("/predictions", json={"mode": "workspace", "ids": [user["id"]]}).json()
    assert reply["created"] == 0 and reply["excluded"] == {"waiting": 1}


def test_workspace_reuses_saved_value_at_same_cutoff(analyst):
    current = analyst.get("/predictions", params={"mode": "workspace"})
    current.raise_for_status()
    row = next((item for item in current.json()["items"] if item["mode"] == "demo"), None)
    if row is None:
        pytest.skip("На первой странице нет действующих прогнозов из учебного набора")
    user_id = row["service_user_id"]
    detail = analyst.get(f"/service-users/{user_id}", params={"mode": "workspace"}).json()
    assert detail["prediction_state"] == "eligible"
    result = analyst.post("/predictions", json={"mode": "workspace", "ids": [user_id]})
    assert result.status_code == 200 and result.json()["created"] == 0
    assert result.json()["items"][0]["id"] == row["id"]
    assert result.json()["items"][0]["as_of"] == detail["cutoff"]

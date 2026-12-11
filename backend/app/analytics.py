import os
from collections import defaultdict
from datetime import date, datetime, time, UTC, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select

from app.demo_clock import clock_shift, demo_anchor
from app.db import engine, events, predictions, receipts, runs, sources, users
from app.domain import STEPS, SCENARIO, DAY, WEEK, eligibility, histories, now, reached, registration_known, snapshot, status
from app.security import operator

router = APIRouter(dependencies=[Depends(operator)])
Mode = Literal["demo", "live", "historical", "workspace"]
Page = Annotated[int, Query(ge=1, le=10000)]


def observation(mode):
    if mode == "demo":
        return demo_anchor()
    end = now()
    return end - clock_shift() if mode == "workspace" else end


def workspace_time(column):
    return case((sources.c.historical, column), else_=column - clock_shift())


def registration_time(mode):
    return workspace_time(users.c.registered_at) if mode == "workspace" else users.c.registered_at


def dataset(mode, date_from=None, date_to=None, device_type=None, registration_method=None, acquisition_source=None):
    end = observation(mode)
    registered = registration_time(mode)
    available_at = func.coalesce(events.c.source_available_at, events.c.received_at)
    if mode == "workspace":
        available_at = workspace_time(available_at)
    elif mode == "live":
        available_at = events.c.received_at
    registration_visible = select(events.c.id).where(
        events.c.service_user_id == users.c.id, events.c.event_type == "registration", available_at <= end,
    ).exists()
    query = select(users).join(sources).where(registered <= end, users.c.scenario_version == SCENARIO, registration_visible)
    if mode in {"live", "demo"}:
        query = query.where(sources.c.historical == (mode == "demo"))
    for key, value in (("device_type", device_type), ("registration_method", registration_method),
                       ("acquisition_source", acquisition_source)):
        if value:
            query = query.where(users.c[key] == value)
    if date_from:
        query = query.where(registered >= datetime.combine(date_from, time.min, UTC))
    if date_to and date_to < date.max:
        query = query.where(registered < datetime.combine(date_to, time.min, UTC) + DAY)
    return query, end


def segment_filters(mode: Mode = "demo", date_from: date | None = None, date_to: date | None = None,
                    device_type: Literal["desktop", "mobile", "tablet"] | None = None,
                    registration_method: Literal["email", "phone", "other"] | None = None,
                    acquisition_source: Literal["organic", "ads", "referral"] | None = None):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Начало периода должно предшествовать окончанию")
    return dataset(mode, date_from, date_to, device_type, registration_method, acquisition_source)


def read_users(conn, query, end, mode, ascending=False):
    registered = registration_time(mode)
    ordering = registered.asc() if ascending else registered.desc()
    if mode != "workspace":
        population = conn.execute(query.order_by(ordering, users.c.id)).mappings().all()
        return population, histories(conn, [row["id"] for row in population], end, historical=mode != "live")
    population = conn.execute(query.add_columns(
        sources.c.historical.label("historical_source"),
        registered.label("display_registration"),
    ).order_by(ordering, users.c.id)).mappings().all()
    archived = [row["id"] for row in population if row["historical_source"]]
    interactive = [row["id"] for row in population if not row["historical_source"]]
    shift = clock_shift()
    history = histories(conn, archived, end, historical=True)
    for user_id in archived:
        history[user_id] = [dict(row, received_at=row["source_available_at"] or row["received_at"])
                            for row in history[user_id]]
    for user_id, rows in histories(conn, interactive, end + shift).items():
        history[user_id] = [dict(row, occurred_at=row["occurred_at"] - shift, received_at=row["received_at"] - shift)
                            for row in rows]
    return [dict(row, registered_at=row["display_registration"]) for row in population], history


def prediction_scope(mode):
    if mode == "workspace":
        return predictions.c.mode == case((sources.c.historical, "demo"), else_="live")
    return predictions.c.mode == mode


def display_prediction(row, mode):
    if mode == "workspace" and row["mode"] == "live":
        return dict(row, as_of=row["as_of"] - clock_shift(), created_at=row["created_at"] - clock_shift())
    return dict(row)


def funnel_rows(counts):
    return [
        dict(code=step, count=count, from_registration=count / counts[0] if counts[0] else None,
             from_previous=count / counts[i - 1] if i and counts[i - 1] else None,
             lost=counts[i - 1] - count if i else 0,
             not_reached_next=count - counts[i + 1] if i + 1 < len(counts) else None)
        for i, (step, count) in enumerate(zip(STEPS, counts))
    ]


def recent_predictions(conn, mode, model_id=None):
    query = select(predictions)
    if mode == "workspace":
        query = query.select_from(predictions.join(users, predictions.c.service_user_id == users.c.id).join(sources, users.c.source_id == sources.c.id))
    query = query.where(prediction_scope(mode))
    if model_id:
        query = query.where(predictions.c.model_run_id == model_id)
    return {row["service_user_id"]: display_prediction(row, mode) for row in conn.execute(
        query.order_by(predictions.c.id),
    ).mappings()}


def aggregate(selection, mode, mature_only=False):
    from app.inference import current_run

    query, end = selection
    if mature_only:
        query = query.where(registration_time(mode) <= end - WEEK)
    with engine.connect() as conn:
        population, history = read_users(conn, query, end, mode)
        run = current_run(conn)
        scores = recent_predictions(conn, mode, run["id"]) if run else {}
    counts = [0] * len(STEPS)
    cohorts = defaultdict(lambda: {"registered": 0, "activated": 0})
    activated = mature = high = scored = 0
    for user in population:
        items = history[user["id"]]
        steps = reached(user, items, end)
        for index in range(steps):
            counts[index] += 1
        state = status(user, items, end)
        active = state == "activated"
        activated += active
        mature += user["registered_at"] + WEEK <= end
        score = scores.get(user["id"])
        if score and (eligibility(user, items, end, mode) if mode == "workspace" else state) == "eligible":
            scored += 1
            high += score["risk_level"] == "high"
        day = user["registered_at"].date()
        week = (day - timedelta(days=day.weekday())).isoformat()
        cohorts[week]["registered"] += 1
        cohorts[week]["activated"] += active
    total = len(population)
    return dict(registered=total, activated=activated, conversion=activated / total if total else None,
                immature=total - mature, high=high, scored=scored, observation=end,
                event_count=sum(map(len, history.values())), saved_clients=sum(user["id"] in scores for user in population),
                funnel=funnel_rows(counts), cohorts=[dict(week=key, **val) for key, val in sorted(cohorts.items())])


@router.get("/analytics/overview")
@router.get("/analytics/funnel")
def overview(mode: Mode = "demo", mature_only: bool = False, selection=Depends(segment_filters)):
    return aggregate(selection, mode, mature_only)


@router.get("/service-users")
def list_users(page: Page = 1, mode: Mode = "demo", state: Literal["activated", "closed", "waiting", "eligible"] | None = None,
               risk: Literal["low", "medium", "high"] | None = None, q: str = Query("", max_length=100),
               ascending: bool = False, selection=Depends(segment_filters)):
    query, end = selection
    if q:
        query = query.where(users.c.external_id.contains(q, autoescape=True))
    with engine.connect() as conn:
        population, history = read_users(conn, query, end, mode, ascending=ascending)
        scores = recent_predictions(conn, mode)
    result = []
    for user in population:
        current = status(user, history[user["id"]], end)
        score = scores.get(user["id"])
        if (state and current != state) or (risk and (not score or score["risk_level"] != risk)):
            continue
        result.append(dict(user, status=current, steps=reached(user, history[user["id"]], end), prediction=score))
    return paginate(result, page)


def paginate(rows, page):
    return dict(items=rows[(page - 1) * 25:page * 25], total=len(rows), page=page, page_size=25)


@router.get("/service-users/{user_id}")
def detail(user_id: int, mode: Mode = "demo"):
    query, end = dataset(mode)
    with engine.connect() as conn:
        matches, histories_by_user = read_users(conn, query.where(users.c.id == user_id), end, mode)
        user = matches[0] if matches else None
        if not user:
            raise HTTPException(404, "Пользователь отсутствует в выбранном режиме")
        history = histories_by_user[user_id]
        scores = conn.execute(select(predictions).where(predictions.c.service_user_id == user_id)
                              .order_by(predictions.c.id.desc()).limit(30)).mappings().all()
        from app.inference import current_run

        active_model = current_run(conn)
        model_ids = {row["model_run_id"] for row in scores}
        if active_model:
            model_ids.add(active_model["id"])
        model_reports = dict(conn.execute(select(runs.c.id, runs.c.report).where(runs.c.id.in_(model_ids))).all())
    cutoff = user["registered_at"] + DAY
    architectures = {
        key: [report["input_units"], *report["parameters"]["hidden_layer_sizes"], 1]
        for key, report in model_reports.items()
    }
    if mode == "workspace":
        preferred = "demo" if user["historical_source"] else "live"
        scores = [display_prediction(row, mode) for row in sorted(scores, key=lambda row: row["mode"] != preferred)]
    return dict(user, architectures=architectures, current_model_version=active_model["id"] if active_model else None,
                cutoff=cutoff, horizon=user["registered_at"] + WEEK, observation=end,
                status=status(user, history, end), steps=reached(user, history, end),
                prediction_state=eligibility(user, history, end, mode),
                features=snapshot(user, history, historical=mode != "live")
                if end >= cutoff and registration_known(user, history, historical=mode != "live") else None,
                events=history, predictions=scores)


@router.get("/demo/config")
def demo_config():
    return {"simulator_url": os.getenv("SIMULATOR_URL", "http://localhost:18081")}


@router.get("/events")
def list_events(page: Page = 1, event_type: str | None = Query(None, max_length=32),
                q: str = Query("", max_length=100), source_id: int | None = None, mode: Mode = "historical",
                clock: Literal["scenario", "actual"] = "scenario"):
    base = events.join(users, events.c.service_user_id == users.c.id).join(sources, events.c.source_id == sources.c.id)
    filters = [events.c.scenario_version == SCENARIO]
    occurred = workspace_time(events.c.occurred_at) if mode == "workspace" else events.c.occurred_at
    received = workspace_time(func.coalesce(events.c.source_available_at, events.c.received_at)) if mode == "workspace" else events.c.received_at
    if mode == "workspace":
        end = observation(mode)
        filters.extend((occurred <= end, received <= end))
        if clock == "actual":
            occurred = events.c.occurred_at
            received = events.c.received_at
    if event_type:
        filters.append(events.c.event_type == event_type)
    if q:
        filters.append(users.c.external_id.contains(q, autoescape=True))
    if source_id is not None:
        filters.append(events.c.source_id == source_id)
    with engine.connect() as conn:
        total = conn.scalar(select(func.count()).select_from(base).where(*filters))
        rows = conn.execute(select(events, users.c.external_id, sources.c.name.label("source"),
                                   occurred.label("display_occurred"), received.label("display_received")).select_from(base)
                            .where(*filters).order_by(occurred.desc(), events.c.id.desc()).limit(25).offset((page - 1) * 25)).mappings().all()
    if mode == "workspace":
        rows = [dict(row, occurred_at=row["display_occurred"], received_at=row["display_received"]) for row in rows]
    return dict(items=rows, total=total, page=page, page_size=25)


@router.get("/events/receipts/summary")
def receipt_summary():
    with engine.connect() as conn:
        totals = conn.execute(select(*(func.coalesce(func.sum(receipts.c[key]), 0).label(key)
                                       for key in ("accepted", "duplicate", "rejected")))).mappings().one()
        recent = conn.execute(select(receipts, sources.c.name.label("source")).join(sources)
                              .order_by(receipts.c.id.desc()).limit(8)).mappings().all()
    return dict(totals=totals, recent=recent)

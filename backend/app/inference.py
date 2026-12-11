import logging
import os
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Literal

import joblib
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.analytics import Mode, Page, dataset, display_prediction, paginate, prediction_scope, read_users, recent_predictions, registration_time
from app.demo_clock import clock_shift
from app.db import engine, predictions, runs, sources, users
from app.domain import DAY, WEEK, FEATURE_VERSION, SCENARIO, eligibility, histories, registration_known, risk, snapshot, status, targets
from app.security import operator

router = APIRouter(dependencies=[Depends(operator)])
ROOT = Path(os.getenv("ARTIFACTS", "artifacts"))
logger = logging.getLogger(__name__)


def current_run(conn):
    return conn.execute(select(runs).where(runs.c.report["feature_version"].astext == FEATURE_VERSION).order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(1)).mappings().first()


def model_path(run):
    path = (ROOT / run["artifact"]).resolve()
    if not path.is_relative_to(ROOT.resolve()) or path.name != "pipeline.joblib":
        raise ValueError("Недопустимый путь модели")
    return path


@lru_cache(maxsize=3)
def load_pipeline(path, modified):
    return joblib.load(path)


def pipeline_for(run):
    path = model_path(run)
    return load_pipeline(path, path.stat().st_mtime_ns)


class Calculation(BaseModel):
    ids: list[int] | None = Field(default=None, min_length=1, max_length=500)
    mode: Mode = "demo"
    limit: int = Field(500, ge=1, le=500)


@router.get("/models/current")
def current():
    with engine.connect() as conn:
        run = current_run(conn)
    if run is None:
        return {"ready": False}
    return dict(ready=model_path(run).is_file(), version=run["id"], created_at=run["created_at"],
                observation=run["observation"], feature_version=run["report"]["feature_version"])


@router.get("/models/metrics")
def metrics():
    with engine.connect() as conn:
        run = current_run(conn)
    if run is None:
        raise HTTPException(404, "Модель отсутствует. Выполните docker compose run --rm tools python -m app.train")
    return run["report"]


@router.get("/models/experiment-population")
def experiment_population():
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        run = current_run(conn)
        if not run:
            raise HTTPException(404, "Эксперимент ещё не сохранён")
        end = run["observation"]
        population, history = read_users(conn, select(users).where(users.c.registered_at <= end, users.c.scenario_version == SCENARIO), end, "historical")
    counts = Counter()
    for user in population:
        start = user["registered_at"]
        rows = history[user["id"]]
        if start + WEEK > end:
            counts["immature"] += 1
        elif not registration_known(user, rows, historical=True):
            counts["registration_unavailable"] += 1
        elif any(target <= start + DAY for target in targets(user, rows)):
            counts["early_activation"] += 1
        else:
            counts["eligible"] += 1
    return dict(version=run["id"], total=len(population), **counts)


@router.get("/predictions/summary")
def prediction_summary(mode: Mode = "demo"):
    query, end = dataset(mode)
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        population, history = read_users(conn, query, end, mode)
        run = current_run(conn)
        scores = {} if not run else recent_predictions(conn, mode, run["id"])
    eligible = {user["id"] for user in population
                if eligibility(user, history[user["id"]], end, mode) == "eligible"}
    risks = Counter(scores[key]["risk_level"] for key in eligible.intersection(scores))
    return dict(observation=end, eligible=len(eligible), calculated=sum(risks.values()),
                risks=dict(risks), version=run["id"] if run else None)


@router.post("/predictions")
def calculate(body: Calculation):
    query, end = dataset(body.mode)
    if body.ids:
        query = query.where(users.c.id.in_(body.ids))
    elif body.mode == "historical":
        query = query.where(users.c.registered_at <= end - WEEK)
    else:
        query = query.where(registration_time(body.mode) > end - WEEK, registration_time(body.mode) <= end - DAY)
    with engine.begin() as conn:
        run = current_run(conn)
        if not run:
            raise HTTPException(409, "Сначала обучите модель командой python -m app.train в контейнере tools")
        try:
            pipeline = pipeline_for(run)
        except (OSError, ValueError, EOFError) as exc:
            logger.warning("Model %s unavailable (%s)", run["id"], type(exc).__name__)
            raise HTTPException(503, "Артефакт модели недоступен. Восстановите архив или обучите модель") from None
        population, history = read_users(conn, query, end, body.mode)
        candidates = []
        excluded = Counter()
        for user in population:
            state = eligibility(user, history[user["id"]], end, body.mode)
            if state == "eligible":
                candidates.append(user)
            else:
                excluded[state] += 1
        if body.ids:
            missing = set(body.ids) - {user["id"] for user in population}
            if missing:
                excluded["not_found"] = len(missing)
        if not candidates:
            return dict(items=[], created=0, reused=0, excluded=dict(excluded), observation=end)
        existing_query = select(predictions)
        if body.mode == "workspace":
            existing_query = existing_query.select_from(predictions.join(users, predictions.c.service_user_id == users.c.id).join(sources, users.c.source_id == sources.c.id))
        existing_query = existing_query.where(predictions.c.model_run_id == run["id"], prediction_scope(body.mode))
        existing = set(conn.scalars(existing_query.with_only_columns(predictions.c.service_user_id)))
        candidates.sort(key=lambda user: user["id"] in existing)
        candidates = candidates[:body.limit]
        existing_query = existing_query.where(predictions.c.service_user_id.in_([user["id"] for user in candidates]))
        pending = [user for user in candidates if user["id"] not in existing]
        features = [snapshot(user, history[user["id"]], historical=body.mode != "live") for user in pending]
        created = 0
        if features:
            scores = pipeline.predict_proba(pd.DataFrame(features))[:, 1]
            rows = []
            for user, feature, score in zip(pending, features, scores):
                stored_mode = body.mode
                cutoff = user["registered_at"] + DAY
                if body.mode == "workspace":
                    stored_mode = "demo" if user["historical_source"] else "live"
                    if stored_mode == "live":
                        cutoff += clock_shift()
                rows.append(dict(service_user_id=user["id"], model_run_id=run["id"], as_of=cutoff,
                                 feature_snapshot=feature, activation_score=float(score), risk_level=risk(score), mode=stored_mode))
            created = len(conn.execute(insert(predictions).values(rows).on_conflict_do_nothing(
                index_elements=["service_user_id", "model_run_id", "as_of", "mode"],
            ).returning(predictions.c.id)).all())
        stored = conn.execute(existing_query.order_by(predictions.c.id)).mappings().all()
        return dict(items=[display_prediction(row, body.mode) for row in stored], created=created, reused=len(stored) - created, excluded=dict(excluded), observation=end)


@router.get("/predictions")
def list_predictions(page: Page = 1, mode: Mode = "demo",
                     risk_level: Literal["high", "medium", "low"] | None = None):
    if mode == "workspace":
        population_query, end = dataset(mode)
        with engine.connect() as conn:
            population, history = read_users(conn, population_query, end, mode)
            run = current_run(conn)
            scores = recent_predictions(conn, mode, run["id"]) if run else {}
        rows = []
        for user in population:
            score = scores.get(user["id"])
            if not score or (risk_level and score["risk_level"] != risk_level):
                continue
            if eligibility(user, history[user["id"]], end, mode) != "eligible":
                continue
            rows.append(dict(score, external_id=user["external_id"], status="eligible", horizon=user["registered_at"] + WEEK))
        return paginate(rows, page)
    _, end = dataset(mode)
    query = select(predictions, users.c.external_id, users.c.registered_at).join(users).where(predictions.c.mode == mode, users.c.scenario_version == SCENARIO)
    if risk_level:
        query = query.where(predictions.c.risk_level == risk_level)
    with engine.connect() as conn:
        rows = conn.execute(query.order_by(predictions.c.id.desc())).mappings().all()
        result = paginate(rows, page)
        history = histories(conn, [row["service_user_id"] for row in result["items"]], end,
                            historical=mode != "live")
    result["items"] = [dict(row, status=status(row, history[row["service_user_id"]], end),
                            horizon=row["registered_at"] + WEEK) for row in result["items"]]
    return result

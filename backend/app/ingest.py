import json
from collections import Counter
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema, field_validator
from sqlalchemy import insert, select

from app.db import engine, events, receipts, sources, users
from app.domain import STEPS, EXTRAS, CATEGORIES, SCENARIO, TARGET, now
from app.security import digest

router = APIRouter()


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_event_id: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    external_id: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    event_type: Literal[*STEPS, *EXTRAS]
    occurred_at: AwareDatetime
    source_available_at: AwareDatetime | None = None
    scenario_version: Literal["v2"] = SCENARIO
    properties: dict[str, Any] = Field(default_factory=dict, max_length=24)

    @field_validator("properties")
    @classmethod
    def json_properties(cls, value):
        try:
            encoded = json.dumps(value, allow_nan=False, ensure_ascii=False)
            if "\x00" in encoded or len(encoded.encode()) > 4096 or "\\u0000" in encoded:
                raise ValueError("Invalid JSONB properties")
        except (UnicodeError, RecursionError):
            raise ValueError("Invalid JSONB properties") from None
        return value


# Document each item while preserving independent validation and partial acceptance.
BatchItem = Annotated[Any, WithJsonSchema(Event.model_json_schema())]


class Batch(BaseModel):
    events: list[BatchItem] = Field(min_length=1, max_length=500)


def store(conn, source, event, received):
    available = event.source_available_at
    if event.occurred_at > received:
        return "future_event"
    if available is not None and (
        not source["historical"] or not event.occurred_at <= available <= received
    ):
        return "invalid_source_availability"

    user = conn.execute(select(users).where(
        users.c.source_id == source["id"], users.c.external_id == event.external_id,
    )).mappings().first()
    values = event.model_dump(exclude={"external_id"})
    values.update(source_id=source["id"], step_code=event.event_type if event.event_type in STEPS else None)
    existing = conn.execute(select(events).where(
        events.c.source_id == source["id"], events.c.external_event_id == event.external_event_id,
    )).mappings().first()
    if existing:
        exact = user and user["id"] == existing["service_user_id"] and all(existing[key] == val for key, val in values.items())
        return "duplicate" if exact else "event_id_conflict"

    if event.event_type == "registration":
        if user:
            return "registration_conflict"
        if any(event.properties.get(key) not in options for key, options in CATEGORIES.items()):
            return "invalid_registration_segment"
        user_id = conn.execute(insert(users).values(
            external_id=event.external_id, source_id=source["id"], registered_at=event.occurred_at,
            scenario_version=event.scenario_version, **{key: event.properties[key] for key in CATEGORIES},
        ).returning(users.c.id)).scalar_one()
    elif not user:
        return "unknown_registration"
    elif event.occurred_at < user["registered_at"]:
        return "before_registration"
    else:
        if user["scenario_version"] != SCENARIO:
            return "scenario_mismatch"
        if event.event_type == TARGET:
            prerequisites = conn.scalars(select(events.c.event_type).where(
                events.c.service_user_id == user["id"], events.c.occurred_at <= event.occurred_at,
                events.c.event_type.in_(("first_login", "profile_saved", "interests_selected")),
            )).all()
            count = event.properties.get("tender_count")
            if set(prerequisites) != {"first_login", "profile_saved", "interests_selected"}:
                return "missing_collection_prerequisites"
            if type(count) is not int or count < 1:
                return "empty_collection"
        user_id = user["id"]
    conn.execute(insert(events).values(service_user_id=user_id, received_at=received, **values))
    return "accepted"


@router.post("/events/batch")
def ingest(batch: Batch, x_source_key: str = Header(default="", max_length=256)):
    with engine.begin() as conn:
        source = conn.execute(select(sources).where(
            sources.c.key_hash == digest(x_source_key), sources.c.is_active,
        ).with_for_update()).mappings().first()
        if not source:
            raise HTTPException(401, "Недействительный ключ источника")
        received = now()
        totals = Counter()
        reasons = Counter()
        for raw in batch.events:
            try:
                event = Event.model_validate(raw)
                outcome = store(conn, source, event, received)
            except ValidationError:
                outcome = "invalid_schema"
            totals[outcome] += 1
            if outcome not in {"accepted", "duplicate"}:
                reasons[outcome] += 1
        result = dict(accepted=totals["accepted"], duplicate=totals["duplicate"], rejected=sum(reasons.values()), reasons=dict(reasons))
        conn.execute(insert(receipts).values(source_id=source["id"], **result))
        return result

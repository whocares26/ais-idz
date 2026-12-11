from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.db import events

SCENARIO = "v2"
FEATURE_VERSION = "tenders-24h-v2"
TARGET = "collection_received"
STEPS = ("registration", "first_login", "profile_saved", TARGET)
EXTRAS = ("login", "page_view", "step_error", "session_started", "interests_selected", "collection_requested")
DAY = timedelta(days=1)
WEEK = timedelta(days=7)
CATEGORIES = {
    "registration_method": ("email", "phone", "other"),
    "device_type": ("desktop", "mobile", "tablet"),
    "acquisition_source": ("organic", "ads", "referral"),
}
NUMERIC = (
    "login_count_24h", "session_count_24h", "page_view_count_24h",
    "completed_steps_24h", "profile_saved_24h", "interests_selected_24h",
    "step_error_count_24h", "minutes_to_first_login", "minutes_since_last_activity_at_cutoff",
)


def now():
    return datetime.now(UTC)


def histories(conn, ids, until=None, historical=False):
    result = defaultdict(list)
    for offset in range(0, len(ids), 5000):
        query = select(events).where(events.c.service_user_id.in_(ids[offset:offset + 5000]))
        if until is not None:
            known_at = (func.coalesce(events.c.source_available_at, events.c.received_at)
                        if historical else events.c.received_at)
            query = query.where(events.c.occurred_at <= until, known_at <= until)
        for event in conn.execute(query.order_by(events.c.occurred_at, events.c.id)).mappings():
            result[event["service_user_id"]].append(event)
    return result


def reached(user, history, limit):
    start = user["registered_at"]
    end = min(limit, start + WEEK)
    index = 0
    for event in history:
        if index == len(STEPS):
            break
        if start <= event["occurred_at"] <= end and event["event_type"] == STEPS[index]:
            index += 1
    return index


def targets(user, history):
    start = user["registered_at"]
    return [row["occurred_at"] for row in history
            if row["event_type"] == TARGET and start <= row["occurred_at"] <= start + WEEK]


def status(user, history, observation):
    start = user["registered_at"]
    if any(time <= observation for time in targets(user, history)):
        return "activated"
    if observation >= start + WEEK:
        return "closed"
    return "waiting" if observation < start + DAY else "eligible"


def availability(row, historical):
    return (row["source_available_at"] if historical else None) or row["received_at"]


def registration_known(user, history, historical):
    cutoff = user["registered_at"] + DAY
    return any(row["event_type"] == "registration" and availability(row, historical) <= cutoff for row in history)


def snapshot(user, history, historical=False):
    start = user["registered_at"]
    cutoff = start + DAY
    early = [
        row for row in history
        if start <= row["occurred_at"] <= cutoff
        and availability(row, historical) <= cutoff
    ]
    kinds = [row["event_type"] for row in early]
    first = next((row["occurred_at"] for row in early if row["event_type"] in ("login", "first_login")), None)
    last = max((row["occurred_at"] for row in early), default=None)
    return {
        **{key: user[key] for key in CATEGORIES},
        "login_count_24h": kinds.count("login") + kinds.count("first_login"),
        "session_count_24h": kinds.count("session_started"),
        "page_view_count_24h": kinds.count("page_view"),
        "completed_steps_24h": len(set(kinds).intersection(STEPS[1:-1])),
        "profile_saved_24h": int("profile_saved" in kinds),
        "interests_selected_24h": int("interests_selected" in kinds),
        "step_error_count_24h": kinds.count("step_error"),
        "minutes_to_first_login": (first - start).total_seconds() / 60 if first else None,
        "minutes_since_last_activity_at_cutoff": (cutoff - last).total_seconds() / 60 if last else None,
    }


def risk(p):
    return "high" if p < .35 else "medium" if p < .70 else "low"


def eligibility(user, history, end, mode):
    start = user["registered_at"]
    if end < start + DAY:
        return "waiting"
    if any(target <= start + DAY for target in targets(user, history)):
        return "early_activation"
    if not registration_known(user, history, historical=mode != "live"):
        return "registration_unavailable"
    current = status(user, history, end)
    if mode == "historical":
        return "eligible" if end >= start + WEEK else "immature"
    return current

import argparse
import json
import math
import os
import random
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from simulator.catalog import SECTORS, REGIONS, matching_tenders

DAY = timedelta(days=1)


def trajectory(rng, external_id, start, observation, historical=True):
    device = rng.choices(("desktop", "mobile", "tablet"), (48, 43, 9))[0]
    method = rng.choices(("email", "phone", "other"), (65, 25, 10))[0]
    channel = rng.choices(("organic", "ads", "referral"), (45, 32, 23))[0]
    engagement = rng.gauss(0, 1) + {"organic": .15, "ads": -.30, "referral": .35}[channel]
    ease = rng.gauss(0, .65) + (.30 if device == "desktop" else -.15)
    records = []

    def add(kind, hours, properties=None):
        occurred = start + timedelta(hours=hours)
        if occurred <= observation:
            row = dict(external_id=external_id, external_event_id=f"{external_id}-{len(records)}",
                       event_type=kind, scenario_version="v2", occurred_at=occurred.isoformat(), properties=properties or {})
            if historical:
                lag = timedelta(minutes=rng.choice([0, 1, 3, 10, 90, 600]))
                row["source_available_at"] = min(observation, occurred + lag).isoformat()
            records.append(row)

    add("registration", 0, dict(device_type=device, registration_method=method, acquisition_source=channel))
    first = max(.03, math.exp(rng.gauss(2 - engagement, 1.12)))
    if first > 165 or rng.random() < .035:
        return records
    add("first_login", first)
    add("session_started", first)
    for _ in range(rng.randrange(1, max(2, int(8 + engagement * 2)))):
        t = first + rng.expovariate(.11 + .11 / (1 + math.exp(-engagement)))
        add("page_view", t)
        if rng.random() < .28:
            add("login", t)
            add("session_started", t)
        if rng.random() < .43 / (1 + math.exp(ease)):
            add("step_error", t)
    profile = first + rng.expovariate(.085) / math.exp(.40 * engagement + .40 * ease)
    if rng.random() < .08:
        return records
    region = rng.choice(list(REGIONS))
    add("profile_saved", profile, {"region": region})
    sectors = rng.sample(list(SECTORS), rng.choices((1, 2, 3), (64, 30, 6))[0])
    selection = profile + rng.expovariate(.18) / math.exp(.3 * ease)
    add("interests_selected", selection, {"sectors": sectors})
    matches = matching_tenders(sectors, region, start.date())
    # Intent and scope influence whether the client returns to request the collection.
    intent = -.35 + .85 * engagement + .60 * ease + .30 * len(matches) + rng.gauss(0, .8)
    if rng.random() < 1 / (1 + math.exp(-intent)):
        requested = selection + rng.expovariate(1 / 34) / math.exp(.42 * engagement)
        add("collection_requested", requested)
        # Delivery may take time or fail even after the request was made.
        if rng.random() > .10:
            delivered = requested + rng.uniform(.1, 5)
            add("collection_received", delivered, {"tender_count": len(matches)})
        else:
            add("step_error", requested + .15, {"action": "collection"})
    return sorted(records, key=lambda event: event["occurred_at"])


def population(size, seed, observation):
    rng = random.Random(seed)
    for index in range(size):
        age = rng.uniform(1.15, 6.6) if index >= size * .86 else rng.uniform(7, 82)
        yield from trajectory(rng, f"tender-{seed}-{observation:%Y%m%d}-{index:05d}",
                              observation - DAY * age, observation)


def send(rows):
    endpoint = os.environ.get("API_URL", "http://localhost:18080/api/v1") + "/events/batch"
    secret = os.environ.get("SOURCE_KEY")
    if not secret:
        raise SystemExit("Задайте SOURCE_KEY в окружении")
    totals = Counter()
    reasons = Counter()

    def post(chunk):
        request = urllib.request.Request(endpoint, data=json.dumps({"events": chunk}).encode(),
                                         headers={"Content-Type": "application/json", "X-Source-Key": secret})
        with urllib.request.urlopen(request, timeout=120) as result:
            report = json.load(result)
        reasons.update(report.pop("reasons"))
        totals.update(report)

    chunk = []
    for row in rows:
        chunk.append(row)
        if len(chunk) == 400:
            post(chunk)
            chunk = []
    if chunk:
        post(chunk)
    print(json.dumps({**totals, "reasons": reasons}, ensure_ascii=False))
    return totals


def demo():
    instant = datetime.now(timezone.utc)
    external_id = f"demo-{uuid4().hex[:12]}"
    event = dict(external_id=external_id, external_event_id=f"{external_id}-0", occurred_at=instant.isoformat(),
                 event_type="registration", scenario_version="v2", properties=dict(device_type="mobile", registration_method="email",
                                                             acquisition_source="organic"))
    print(f"ID: {external_id}")
    return external_id, send([event, event, dict(event, event_type="unknown")])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["generate", "demo"])
    parser.add_argument("--count", type=int, default=3600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--observation", default=os.getenv("OBSERVATION", "2026-12-01T12:00:00Z"))
    args = parser.parse_args()
    if args.command == "demo":
        demo()
    else:
        observation = datetime.fromisoformat(args.observation)
        if observation.utcoffset() is None or observation > datetime.now(timezone.utc) or args.count < 1:
            parser.error("Дата должна быть timezone-aware, в прошлом; размер должен быть положительным")
        if send(population(args.count, args.seed, observation))["rejected"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()

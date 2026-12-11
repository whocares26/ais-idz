"""Shared mapping from real UTC timestamps to the training cohort's demo clock."""
import os
from datetime import datetime, UTC


def demo_anchor():
    return datetime.fromisoformat(os.getenv("OBSERVATION", "2026-12-01T12:00:00Z")).astimezone(UTC)


def clock_shift():
    origin = datetime.fromisoformat(os.getenv("DEMO_CLOCK_ORIGIN", "2026-12-07T12:00:00Z"))
    return origin - demo_anchor()

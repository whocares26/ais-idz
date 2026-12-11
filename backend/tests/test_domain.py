from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from app.domain import DAY, STEPS, WEEK, eligibility, reached, snapshot, status
from app.train import example, split

START = datetime(2026, 9, 1, tzinfo=UTC)
USER = dict(id=19, external_id="synthetic", registered_at=START, device_type="mobile",
            acquisition_source="organic", registration_method="email")


def event(kind, elapsed, delay=timedelta()):
    occurred = START + elapsed
    return dict(event_type=kind, occurred_at=occurred, received_at=occurred + DAY * 20,
                source_available_at=occurred + delay)


def test_funnel_order_duplicates_and_inclusive_horizon():
    history = [
        event("registration", timedelta()), event("profile_saved", DAY),
        event("first_login", DAY * 2), event("first_login", DAY * 3),
        event("profile_saved", DAY * 4), event("interests_selected", DAY * 5),
        event("collection_received", WEEK),
    ]
    assert reached(USER, history, START + WEEK) == len(STEPS)
    assert reached(USER, history, START + WEEK - timedelta(microseconds=1)) == len(STEPS) - 1
    assert reached(USER, history[:4], START + WEEK) == 2


def test_cutoff_inclusive_and_unavailable_or_future_events_do_not_change_snapshot():
    history = [event("registration", timedelta()), event("first_login", DAY)]
    baseline = snapshot(USER, history, historical=True)
    assert baseline["login_count_24h"] == 1
    assert baseline["minutes_to_first_login"] == 1440
    assert baseline["minutes_since_last_activity_at_cutoff"] == 0
    assert snapshot(USER, history + [event("step_error", DAY, DAY), event("page_view", DAY * 2)], True) == baseline
    assert snapshot(USER, history, historical=False)["login_count_24h"] == 0
    assert eligibility(USER, history, START + DAY, "live") == "registration_unavailable"


@pytest.mark.parametrize("target,expected", [(DAY, None), (DAY + timedelta(microseconds=1), 1),
                                            (WEEK, 1), (WEEK + timedelta(microseconds=1), 0)])
def test_training_boundaries(target, expected):
    history = [event("registration", timedelta()), event("collection_received", target)]
    result = example(USER, history, START + DAY * 8)
    assert (result["label"] if result else None) == expected
    assert example(USER, history, START + WEEK - timedelta(microseconds=1)) is None


def test_prediction_eligibility_differs_from_observed_status():
    registration = event("registration", timedelta())
    assert eligibility(USER, [registration], START + DAY - timedelta(seconds=1), "demo") == "waiting"
    assert eligibility(USER, [registration], START + DAY, "demo") == "eligible"
    assert eligibility(USER, [registration, event("collection_received", DAY)], START + DAY, "demo") == "early_activation"
    late = [registration, event("collection_received", DAY * 5)]
    assert eligibility(USER, late, START + WEEK, "historical") == "eligible"
    assert status(USER, late, START + WEEK) == "activated"
    assert eligibility(USER, [registration], START + WEEK, "demo") == "closed"


def test_split_embargo_and_disjoint_users():
    data = pd.DataFrame(dict(user_id=i, registered_at=START + timedelta(hours=i * 4), label=i % 2)
                        for i in range(500))
    partitions = split(data)
    for left, right in zip(partitions.values(), list(partitions.values())[1:]):
        assert set(left.user_id).isdisjoint(right.user_id)
        assert left.registered_at.max() + WEEK < right.registered_at.min()
    assert all(set(part.label) == {0, 1} for part in partitions.values())

def test_request_and_selection_are_not_activation():
    history = [event("registration", timedelta()), event("first_login", timedelta(hours=1)),
               event("profile_saved", timedelta(hours=2)), event("interests_selected", timedelta(hours=3)),
               event("collection_requested", DAY)]
    assert reached(USER, history, START + WEEK) == 3
    assert example(USER, history, START + WEEK)["label"] == 0
    assert snapshot(USER, history, historical=True)["interests_selected_24h"] == 1

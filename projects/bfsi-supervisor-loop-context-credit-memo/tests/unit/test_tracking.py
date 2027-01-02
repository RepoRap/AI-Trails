import itertools

import pytest

from creditmemo.tracking import Frontier, Point


def test_settings_cannot_be_chosen_on_test_results():
    tracker = Frontier()
    tracker.record("test", Point("receipts", "keep", 0.0, 0.9, 0.1))
    with pytest.raises(PermissionError):
        tracker.choose_mode("receipts", "test")


def test_frontier_drops_exactly_the_beaten_points():
    tracker = Frontier()
    levels = (0.0, 0.5, 1.0)
    for i, (h, u, a) in enumerate(itertools.product(levels, repeat=3)):
        if i % 4:
            tracker.record("validation", Point(f"arm{i:02}", "keep", h, u, a))
    points, best = tracker.points("validation"), tracker.best("validation")
    for p in points:
        beaten = any(
            q.harm <= p.harm and q.unaided >= p.unaided and q.asked <= p.asked and q[2:] != p[2:]
            for q in points
        )
        assert (p in best) is not beaten


def test_less_harm_comes_before_more_work():
    tracker = Frontier()
    tracker.record("validation", Point("a", "blend", 0.00, 0.4, 0.6))
    tracker.record("validation", Point("a", "keep", 0.10, 0.9, 0.1))
    tracker.record("validation", Point("a", "dedupe", 0.001, 0.6, 0.4))
    assert tracker.choose_mode("a") == "dedupe"

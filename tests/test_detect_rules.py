"""Detection aggregation rules: 3 attempts, pass on >=2 successes, MIN success latency."""
from backend.database import db
from backend.detect import service as detect_service
from backend.testers.engine import Outcome


def test_pass_with_two_of_three_successes_and_min_latency():
    db.set_setting("detect_attempts", 3)
    db.set_setting("detect_pass_min", 2)
    outcomes = [
        Outcome(True, 120),
        Outcome(False, None, "timeout", "超时"),
        Outcome(True, 90),
    ]
    agg = detect_service._evaluate(outcomes)
    assert agg["ok"] is True
    assert agg["success_count"] == 2
    assert agg["attempts"] == 3
    assert agg["latency_ms"] == 90


def test_fail_with_only_one_success():
    db.set_setting("detect_pass_min", 2)
    outcomes = [Outcome(True, 60), Outcome(False, None, "status", "403"),
                Outcome(False, None, "connect", "拒绝")]
    agg = detect_service._evaluate(outcomes)
    assert agg["ok"] is False
    assert agg["success_count"] == 1
    assert agg["latency_ms"] == 60


def test_no_success_means_no_latency():
    outcomes = [Outcome(False, None, "timeout"), Outcome(False, None, "connect"),
                Outcome(False, None, "status")]
    agg = detect_service._evaluate(outcomes)
    assert agg["ok"] is False
    assert agg["success_count"] == 0
    assert agg["latency_ms"] is None


def test_pass_threshold_is_configurable():
    db.set_setting("detect_pass_min", 3)
    outcomes = [Outcome(True, 100), Outcome(True, 110), Outcome(False, None, "timeout")]
    assert detect_service._evaluate(outcomes)["ok"] is False
    db.set_setting("detect_pass_min", 2)
    assert detect_service._evaluate(outcomes)["ok"] is True

"""Speed grade default thresholds and boundary mapping."""
from backend.speed import speedtest


def test_default_thresholds():
    th = speedtest.grade_thresholds()
    assert th["excellent"] == 3
    assert th["good"] == 1.2
    assert th["poor"] == 0.5


def test_grade_boundaries():
    th = speedtest.grade_thresholds()
    assert speedtest.grade_for(3, th)["key"] == "excellent"
    assert speedtest.grade_for(6.2, th)["key"] == "excellent"
    assert speedtest.grade_for(2.9, th)["key"] == "good"
    assert speedtest.grade_for(1.2, th)["key"] == "good"
    assert speedtest.grade_for(1.1, th)["key"] == "poor"
    assert speedtest.grade_for(0.5, th)["key"] == "poor"
    assert speedtest.grade_for(0.3, th)["key"] == "danger"

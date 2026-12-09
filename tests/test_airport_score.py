"""Airport score: address weights, latency bands, anomaly deduction, time buckets."""
from backend.services import airport_score as S


def test_address_weights_core_fixed_and_others_split():
    w = S.address_weights(["GG", "GH", "YT", "TG"])
    assert w == {"GG": .25, "GH": .25, "YT": .25, "TG": .25}
    w = S.address_weights(["GG", "GH", "YT"])
    assert w["GG"] == .25 and w["GH"] == .25 and w["YT"] == .5
    w = S.address_weights(["GG", "GH"])
    assert w == {"GG": .5, "GH": .5}
    w = S.address_weights(["YT", "TG", "XX"])  # no core: whole pool split equally
    assert all(abs(v - 1 / 3) < 1e-9 for v in w.values())
    assert S.address_weights([]) == {}


def test_latency_bands_cumulative():
    assert S.latency_score(100) == 100
    assert S.latency_score(101) == 50
    assert S.latency_score(250) == 50
    assert S.latency_score(251) == 30
    assert S.latency_score(500) == 30
    assert S.latency_score(501) == 15
    assert S.latency_score(1000) == 15
    assert S.latency_score(1001) == 5
    assert S.latency_score(None) is None


def test_grade_scores_cumulative():
    assert S.grade_score("excellent") == 100
    assert S.grade_score("good") == 50
    assert S.grade_score("poor") == 20
    assert S.grade_score("danger") == 5
    assert S.grade_score(None) is None


def test_anomaly_deducted_once_not_in_base():
    stat = S.node_performance([(True, 100), (True, 100), (False, None), (False, None)])
    assert stat["base"] == 100.0          # failures never enter the base
    assert stat["anomaly"] == 0.5
    assert S.quality_score(stat) == 50.0  # single deduction


def test_all_failed_node_scores_zero():
    stat = S.node_performance([(False, None)])
    assert S.quality_score(stat) == 0.0


def test_download_failure_is_anomaly_not_grade():
    ok = S.download_node("good", False)
    bad = S.download_node(None, True)
    assert S.quality_score(ok) == 50.0
    assert S.quality_score(bad) == 0.0
    assert S.download_node(None, False) is None  # missing != success


def test_time_buckets_renormalize_for_performance():
    assert S.time_weighted({"peak": 90, "day": 80, "night": 70}) == 85.0
    assert S.time_weighted({"peak": 90}) == 90.0


def test_stability_missing_bucket_weight_not_transferred():
    assert S.time_weighted({"peak": 100}, transfer=False) == 60.0
    assert S.time_weighted({"peak": 100, "day": 100}, transfer=False) == 90.0


def test_missing_stability_bucket_flags_insufficient():
    res = S.score_airport(perf_buckets={"peak": [90]},
                          stability_buckets={"peak": [0.0]}, active_days=7)
    assert res["dimensions"]["stability"] == 60.0
    assert set(res["missing_buckets"]) == {"day", "night"}
    assert res["data_status"] == "partial"
    assert res["suggestion"] != "renew"


def test_equal_weight_nodes_inside_bucket():
    assert S.mean_bucket([100.0, 0.0]) == 50.0
    assert S.mean_bucket([]) is None


def test_sufficiency_tiers_block_renewal():
    full = S.score_airport(perf_buckets={"peak": [90], "day": [90], "night": [90]},
                           download_buckets={"peak": [90]},
                           stability_buckets={"peak": [0.0], "day": [0.0], "night": [0.0]},
                           active_days=7)
    assert full["data_status"] == "sufficient"
    assert full["suggestion"] == "renew"

    partial = S.score_airport(perf_buckets={"peak": [90]},
                              stability_buckets={"peak": [0.0], "day": [0.0], "night": [0.0]},
                              active_days=4)
    assert partial["data_status"] == "partial"
    assert partial["suggestion"] != "renew"

    thin = S.score_airport(perf_buckets={"peak": [90]},
                           stability_buckets={"peak": [0.0], "day": [0.0], "night": [0.0]},
                           active_days=2)
    assert thin["data_status"] == "insufficient"


def test_no_data_scores_none_not_zero():
    res = S.score_airport()
    assert res["total"] is None
    assert res["suggestion"] is None
    assert not res["complete"]


def test_missing_dimension_renormalizes_overall_weights():
    res = S.score_airport(perf_buckets={"peak": [80]},
                          stability_buckets={"peak": [0.0], "day": [0.0], "night": [0.0]},
                          active_days=7)
    assert res["dimensions"]["download"] is None
    assert res["weights"]["performance"] == round(70 / 90 * 100, 1)
    assert res["total"] == round((80 * 70 + 100 * 20) / 90, 1)


def test_core_unreliable_blocks_renewal():
    res = S.score_airport(stability_buckets={"peak": [0.0], "day": [0.0], "night": [0.0]},
                          active_days=7)
    assert not res["core_reliable"]
    assert res["suggestion"] != "renew"
"""Airport score: time buckets, continuous speed, volatility, sufficiency tiers."""
from backend.services import airport_score as S

TH = {"excellent": 5.0, "good": 2.0, "poor": 0.5}


def test_time_weighted_full_buckets():
    res = S.score_airport(
        avail_buckets={"peak": 90, "day": 80, "night": 70},
        qual_buckets={"peak": 80}, download=None, stability=None, active_days=7)
    # 90*.6 + 80*.3 + 70*.1 = 85
    assert res["dimensions"]["availability"] == 85.0
    # single valid bucket renormalizes to its own score
    assert res["dimensions"]["qualified"] == 80.0


def test_missing_bucket_renormalizes_not_zero():
    res = S.score_airport(avail_buckets={"peak": 90, "night": 70},
                          qual_buckets=None, active_days=7)
    # (90*.6 + 70*.1) / 0.7 = 87.1
    assert res["dimensions"]["availability"] == 87.1


def test_continuous_speed_no_grade_jump():
    assert S.speed_score_continuous(0.5, TH) == 40.0
    assert S.speed_score_continuous(2.0, TH) == 60.0
    assert S.speed_score_continuous(5.0, TH) == 80.0
    low = S.speed_score_continuous(1.49, TH)
    high = S.speed_score_continuous(1.51, TH)
    assert abs(high - low) < 1.0  # continuous across the old good/poor boundary


def test_speed_above_excellent_scales_toward_100():
    assert S.speed_score_continuous(10.0, TH) == 100.0
    assert S.speed_score_continuous(None, TH) is None


def test_download_quality_factors():
    assert S.download_quality(2, 2, "normal", "ok") == 100.0
    q = S.download_quality(1, 2, "low", "partial")
    assert q == round(100 * 0.5 * 0.6 * 0.7, 1)


def test_download_internal_weights():
    res = S.score_airport(download={"quality": 100, "speed": 80}, active_days=7)
    assert res["dimensions"]["download"] == round(0.3 * 100 + 0.7 * 80, 1)


def test_stability_penalizes_volatility_not_just_mean():
    steady = S.stability_subject([90, 90, 90])
    volatile = S.stability_subject([100, 100, 70])
    assert steady["mean"] == volatile["mean"] == 90.0
    assert steady["score"] > volatile["score"]


def test_sufficiency_tiers_block_renewal():
    full = S.score_airport(avail_buckets={"peak": 90}, qual_buckets={"peak": 90},
                           download={"quality": 90, "speed": 90},
                           stability={"qualified": {"score": 90, "mean": 90, "std": 0, "n": 3}},
                           active_days=7)
    assert full["data_status"] == "sufficient"
    assert full["suggestion"] == "renew"

    partial = S.score_airport(avail_buckets={"peak": 90}, qual_buckets={"peak": 90},
                              active_days=4)
    assert partial["data_status"] == "partial"
    assert partial["suggestion"] != "renew"

    thin = S.score_airport(avail_buckets={"peak": 90}, qual_buckets={"peak": 90}, active_days=2)
    assert thin["data_status"] == "insufficient"


def test_no_data_scores_none_not_zero():
    res = S.score_airport()
    assert res["total"] is None
    assert res["suggestion"] is None
    assert not res["complete"]


def test_core_unreliable_blocks_renewal():
    # availability missing -> core not reliable, even with a high qualified score
    res = S.score_airport(qual_buckets={"peak": 95}, active_days=7)
    assert not res["core_reliable"]
    assert res["suggestion"] != "renew"

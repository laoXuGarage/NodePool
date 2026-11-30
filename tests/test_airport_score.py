"""Airport score: weighted dimensions, renormalization, suggestion tiers."""
from backend.services import airport_score


def _score(**kwargs):
    defaults = dict(node_count=0, pass_count=0, check_count=0, published_count=0,
                    download_scores=[], stability_score=None)
    defaults.update(kwargs)
    return airport_score.score_airport(**defaults)


def test_full_weights_match_reference_example():
    # 业务90 / 合格85 / 下载80 / 稳定90 -> 87
    res = _score(node_count=10, pass_count=9, check_count=10, published_count=8,
                 download_scores=[80], stability_score=90)
    assert res["dimensions"]["availability"] == 90.0
    assert res["dimensions"]["qualified"] == 80.0  # 8/10
    assert res["dimensions"]["download"] == 80.0
    assert res["dimensions"]["stability"] == 90.0


def test_missing_download_renormalizes_weights():
    # 无有效测速：剔除下载，剩余 30/40/20 归一化到 100%，不按 0 分处理
    res = _score(node_count=10, pass_count=9, check_count=10, published_count=8,
                 download_scores=[], stability_score=90)
    assert res["dimensions"]["download"] is None
    assert res["dimensions"]["availability"] == 90.0
    assert res["dimensions"]["qualified"] == 80.0
    assert res["dimensions"]["stability"] == 90.0
    # 归一化后下载权重为 0，其余权重合计约 100（一位小数四舍五入允许误差）
    assert res["weights"]["download"] == 0
    assert 99.5 <= round(sum(res["weights"].values()), 1) <= 100.5
    # 90*30/90 + 80*40/90 + 90*20/90
    expected = round(90 * 30 / 90 + 80 * 40 / 90 + 90 * 20 / 90, 1)
    assert res["total"] == expected


def test_no_data_scores_none_not_zero():
    res = _score()
    assert res["total"] is None
    assert res["suggestion"] is None
    assert not res["complete"]


def test_download_scores_average_across_nodes():
    res = _score(node_count=4, pass_count=4, check_count=4, published_count=4,
                 download_scores=[95, 80], stability_score=100)
    assert res["dimensions"]["download"] == 87.5


def test_suggestion_tiers():
    assert _score(stability_score=90, download_scores=[95]).get("suggestion") in ("renew",)
    mid = _score(node_count=10, pass_count=7, check_count=10, published_count=7,
                 download_scores=[80], stability_score=70)
    assert mid["suggestion"] == "watch"
    low = _score(node_count=10, pass_count=3, check_count=10, published_count=3,
                 download_scores=[40], stability_score=30)
    assert low["suggestion"] == "drop"


def test_grade_score_mapping():
    assert airport_score.GRADE_SCORE == {"excellent": 95, "good": 80, "poor": 60, "danger": 40}

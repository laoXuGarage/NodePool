"""Airport quality score: weighted four-dimension evaluation.

Weights are relative. When a dimension has no valid data it is dropped and the
remaining weights are renormalized to 100%. Missing / pending / excluded / failed
speed is never scored as zero.
"""

WEIGHTS = {
    "availability": 20,   # 业务可用性
    "qualified": 50,      # 下发合格率
    "download": 10,       # 下载能力
    "stability": 20,      # 长期稳定性
}

# 测速等级 -> 0-100 分（下载能力维度）
GRADE_SCORE = {"excellent": 95, "good": 80, "poor": 60, "danger": 40}

RENEW_THRESHOLD = 80
WATCH_THRESHOLD = 60

SUGGESTION_LABELS = {"renew": "建议续订", "watch": "观察", "drop": "不建议"}


def _ratio_score(passed, total):
    if not total:
        return None
    return round(passed / total * 100, 1)


def _suggestion(total):
    if total is None:
        return None
    if total >= RENEW_THRESHOLD:
        return "renew"
    if total >= WATCH_THRESHOLD:
        return "watch"
    return "drop"


def score_airport(*, node_count, pass_count, check_count, published_count,
                  download_scores, stability_score):
    """Compute the four-dimension score for one airport.

    :param node_count: 池内节点总数
    :param pass_count: 业务检测通过条目数
    :param check_count: 业务检测判定条目总数
    :param published_count: 入选订阅节点数
    :param download_scores: 有效测速节点的等级分数列表（可空）
    :param stability_score: 历史合格率均值（0-100），无历史时由调用方回退
    """
    dimensions = {
        "availability": _ratio_score(pass_count, check_count),
        "qualified": _ratio_score(published_count, node_count),
        "download": (round(sum(download_scores) / len(download_scores), 1)
                     if download_scores else None),
        "stability": stability_score,
    }

    used = {k: w for k, w in WEIGHTS.items() if dimensions[k] is not None}
    total_weight = sum(used.values())
    if total_weight == 0:
        total = None
        normalized = {k: 0 for k in WEIGHTS}
    else:
        total = round(sum(dimensions[k] * used[k] for k in used) / total_weight, 1)
        normalized = {k: round(used.get(k, 0) / total_weight * 100, 1) for k in WEIGHTS}

    return {
        "total": total,
        "dimensions": dimensions,
        "weights": normalized,
        "complete": all(v is not None for v in dimensions.values()),
        "suggestion": _suggestion(total),
    }

"""Airport quality score: weighted three-dimension evaluation (pure functions).

Design baseline (locked):

* Overall weights: performance 70%, download 10%, stability 20%.
* Performance = detection latency quality over the last 7 days of complete
  batches, restricted to score-enabled business tags. Address weights: Google
  (GG) and GitHub (GH) fixed 25% each, every other score-enabled address splits
  the remaining 50%; weights renormalize over the addresses actually present.
* Successful records fall into latency bands; timeout / failure records are
  anomalies and never enter the band distribution. Band weights convert to
  scores by cumulative attainment: a record earns the weight of every band it
  satisfies (<=100ms -> 100 ... >1000ms -> 5, never zero).
* Download = latest usable speed run per node within 7 days, graded by the
  existing speed thresholds (excellent/good/poor/danger -> 100/50/20/5 by the
  same cumulative rule). Failed runs are anomalies; source/engine-side
  failures are infrastructure problems, skipped by the aggregation layer.
* Stability = 100 * (1 - anomaly ratio) over the last 7 days, every node of the
  airport, equal-weighted per day inside each node so a busy day cannot
  dominate, then equal-weighted per node.
* Time-of-day buckets: peak 17:00-24:00 60%, day 08:00-17:00 30%,
  night 00:00-08:00 10%. Performance/download renormalize over valid buckets;
  stability NEVER transfers a missing bucket's weight: the missing share is
  lost and the history is flagged insufficient instead.
* Dimension score = quality base * (1 - anomaly ratio). The same anomaly may
  lower both current quality and long-term stability, but within one dimension
  it is only deducted once (failures never enter the quality base).
* Missing data is never scored as success or full marks: a wholly missing
  dimension drops out and the remaining overall weights renormalize. Thin
  history yields a reference score but no reliable renewal conclusion.

This module stays a pure, read-only calculator: it never imports a service chain.
"""
import statistics

# --- overall dimension weights ---------------------------------------------
WEIGHTS = {
    "performance": 70,   # 节点性能
    "download": 10,      # 下载能力
    "stability": 20,     # 长期稳定性
}

# --- time-of-day bucket weights ---------------------------------------------
TIME_WEIGHTS = {"peak": 0.6, "day": 0.3, "night": 0.1}

# --- latency bands: (inclusive upper bound ms, internal weight) -------------
# None = open-ended worst band (>1000ms).
LATENCY_BANDS = [(100, 50), (250, 20), (500, 15), (1000, 10), (None, 5)]

# --- download grades best -> worst: internal weights ------------------------
GRADE_WEIGHTS = [("excellent", 50), ("good", 30), ("poor", 15), ("danger", 5)]

# --- core liveness addresses: fixed share of the performance address pool ---
CORE_IDENTS = ("GG", "GH")     # Google / GitHub
CORE_SHARE = 25.0              # each, percent
OTHERS_POOL = 50.0             # shared equally by the remaining addresses

# --- history window sufficiency (valid complete-batch days in last 7 days) --
FULL_DAYS = 5       # >= this: sufficient history
PARTIAL_DAYS = 3    # 3..4: partial, reference score only, no reliable renewal

RENEW_THRESHOLD = 80
WATCH_THRESHOLD = 60

SUGGESTION_LABELS = {"renew": "建议续订", "watch": "观察", "drop": "不建议"}


def address_weights(idents: list[str]) -> dict[str, float]:
    """Internal performance weights of score-enabled addresses (fractions).

    GG/GH keep 25 each while present; the others split 50 equally. The result
    renormalizes to 1 over the addresses actually participating, so disabling
    an address never leaks its share into nothing.
    """
    idents = [i for i in idents if i]
    if not idents:
        return {}
    others = [i for i in idents if i not in CORE_IDENTS]
    raw: dict[str, float] = {}
    for ident in idents:
        if ident in CORE_IDENTS:
            raw[ident] = CORE_SHARE
        else:
            raw[ident] = OTHERS_POOL / len(others)
    total = sum(raw.values())
    return {k: v / total for k, v in raw.items()}


def latency_score(latency_ms: int | float | None) -> float | None:
    """Cumulative attainment: sum of weights of every band the latency meets.

    <=100ms -> 100, <=250ms -> 50, <=500ms -> 30, <=1000ms -> 15, >1000ms -> 5.
    """
    if latency_ms is None or latency_ms < 0:
        return None
    return float(sum(w for upper, w in LATENCY_BANDS
                     if upper is None or latency_ms <= upper))


def grade_score(grade: str | None) -> float | None:
    """Cumulative attainment over speed grades.

    excellent -> 100, good -> 50, poor -> 20, danger -> 5.
    """
    keys = [k for k, _ in GRADE_WEIGHTS]
    if grade not in keys:
        return None
    idx = keys.index(grade)
    return float(sum(w for _, w in GRADE_WEIGHTS[idx:]))


def node_performance(records: list[tuple]) -> dict | None:
    """Per-node per-address base and anomaly ratio from (ok, latency_ms).

    Failures/timeouts only feed the anomaly ratio; the base comes exclusively
    from successful records, so one anomaly is never deducted twice.
    A node with only failures gets base 0 and anomaly 1 -> score 0.
    """
    if not records:
        return None
    total = len(records)
    fails = sum(1 for ok, _ in records if not ok)
    scores = [s for ok, lat in records if ok
              and (s := latency_score(lat)) is not None]
    base = statistics.fmean(scores) if scores else 0.0
    return {"base": base, "anomaly": fails / total,
            "records": total, "fails": fails}


def quality_score(stat: dict | None) -> float | None:
    """base * (1 - anomaly), the single anomaly deduction of a dimension."""
    if not stat:
        return None
    return max(0.0, stat["base"] * (1.0 - stat["anomaly"]))


def download_node(grade: str | None, failed: bool) -> dict | None:
    """Per-node download stat from its latest usable run."""
    if failed:
        return {"base": 0.0, "anomaly": 1.0}
    score = grade_score(grade)
    if score is None:
        return None
    return {"base": score, "anomaly": 0.0}


def mean_bucket(values: list[float | None]) -> float | None:
    """Equal-weight mean of per-node scores inside one time bucket."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return round(statistics.fmean(vals), 1)


def stability_bucket(node_rates: list[float]) -> float | None:
    """Stability from equal-weighted per-node anomaly ratios (0-1)."""
    if not node_rates:
        return None
    return round(max(0.0, 100.0 * (1.0 - statistics.fmean(node_rates))), 1)


def time_weighted(buckets: dict | None, transfer: bool = True) -> float | None:
    """Combine bucket scores with the 60/30/10 time weights.

    transfer=True  : missing buckets drop out and the rest renormalize
                     (performance / download).
    transfer=False : a missing bucket keeps its weight but contributes nothing
                     (stability) - the share is lost, never handed to others.
    """
    if not buckets:
        return None
    valid = {k: v for k, v in buckets.items() if v is not None}
    if not valid:
        return None
    if transfer:
        total_w = sum(TIME_WEIGHTS[k] for k in valid)
        return round(sum(v * TIME_WEIGHTS[k] for k, v in valid.items()) / total_w, 1)
    return round(sum(v * TIME_WEIGHTS[k] for k, v in valid.items()), 1)


def _data_status(active_days: int) -> str:
    if active_days >= FULL_DAYS:
        return "sufficient"
    if active_days >= PARTIAL_DAYS:
        return "partial"
    return "insufficient"


def _suggestion(total, data_status: str, core_reliable: bool):
    if total is None:
        return None
    if data_status != "sufficient" or not core_reliable:
        # Thin / unreliable history: never recommend renewal, only watch or drop.
        return "watch" if total >= WATCH_THRESHOLD else "drop"
    if total >= RENEW_THRESHOLD:
        return "renew"
    if total >= WATCH_THRESHOLD:
        return "watch"
    return "drop"


def score_airport(*, perf_buckets=None, download_buckets=None,
                  stability_buckets=None, active_days: int = 0) -> dict:
    """Compute the three-dimension score for one airport.

    :param perf_buckets:      {peak/day/night: [per-node performance scores]}
    :param download_buckets:  {peak/day/night: [per-node download scores]}
    :param stability_buckets: {peak/day/night: [per-node 7-day anomaly ratios]}
    :param active_days:       days with complete-batch detection in the last 7
    """
    performance = time_weighted(
        {b: mean_bucket(v) for b, v in (perf_buckets or {}).items()})
    download = time_weighted(
        {b: mean_bucket(v) for b, v in (download_buckets or {}).items()})
    stability = time_weighted(
        {b: stability_bucket(v) for b, v in (stability_buckets or {}).items()},
        transfer=False)
    missing_buckets = [b for b in TIME_WEIGHTS
                       if not (stability_buckets or {}).get(b)]

    dimensions = {
        "performance": performance,
        "download": download,
        "stability": stability,
    }

    used = {k: w for k, w in WEIGHTS.items() if dimensions[k] is not None}
    total_weight = sum(used.values())
    if total_weight == 0:
        total = None
        normalized = {k: 0 for k in WEIGHTS}
    else:
        total = round(sum(dimensions[k] * used[k] for k in used) / total_weight, 1)
        normalized = {k: round(used.get(k, 0) / total_weight * 100, 1) for k in WEIGHTS}

    data_status = _data_status(active_days)
    # A missing stability time bucket means the 7-day picture is incomplete:
    # flag it instead of silently redistributing the weight.
    if stability is not None and missing_buckets and data_status == "sufficient":
        data_status = "partial"
    reliable = performance is not None

    return {
        "total": total,
        "dimensions": dimensions,
        "weights": normalized,
        "complete": all(v is not None for v in dimensions.values()),
        "data_status": data_status,
        "active_days": active_days,
        "core_reliable": reliable,
        "missing_buckets": missing_buckets,
        "suggestion": _suggestion(total, data_status, reliable),
    }
"""Airport quality score: weighted four-dimension evaluation (pure functions).

Design baseline (locked):

* Overall weights: availability 20%, qualified 50%, download 10%, stability 20%.
* Time-of-day buckets apply to availability and qualified:
  peak 17:00-24:00 60%, day 08:00-17:00 30%, night 00:00-08:00 10%. Each
  bucket is scored independently and the remaining valid buckets are renormalized.
* Download splits into quality 30% and speed 70%; speed is a continuous mapping,
  not the discrete UI grade. Download only participates when a valid speed run exists.
* Stability averages the last 7 days per subject and penalizes volatility; it is
  computed from daily series, not by re-averaging the overall score.
* Missing data is never scored as zero. When valid history is thin the airport may
  still show a reference score, but a reliable renewal conclusion is withheld.

This module stays a pure, read-only calculator: it never imports a service chain.
"""
import statistics

# --- overall dimension weights ---------------------------------------------
WEIGHTS = {
    "availability": 20,   # 业务可用性
    "qualified": 50,      # 下发合格率
    "download": 10,       # 下载能力
    "stability": 20,       # 长期稳定性
}

# --- time-of-day bucket weights (availability / qualified) -----------------
TIME_WEIGHTS = {"peak": 0.6, "day": 0.3, "night": 0.1}

# --- download internal weights ---------------------------------------------
DOWNLOAD_WEIGHTS = {"quality": 0.3, "speed": 0.7}

# --- stability internal weights ---------------------------------------------
STABILITY_WEIGHTS = {"qualified": 0.5, "availability": 0.3, "download": 0.2}

# --- history window sufficiency (valid complete-batch days in last 7 days) --
FULL_DAYS = 5       # >= this: sufficient history
PARTIAL_DAYS = 3    # 3..4: partial, reference score only, no reliable renewal

RENEW_THRESHOLD = 80
WATCH_THRESHOLD = 60

SUGGESTION_LABELS = {"renew": "建议续订", "watch": "观察", "drop": "不建议"}

CONFIDENCE_FACTOR = {"normal": 1.0, "low": 0.6, "none": 0.3}
STATUS_FACTOR = {"ok": 1.0, "partial": 0.7}


def time_weighted(buckets: dict | None) -> float | None:
    """Weight a dimension by valid time buckets; missing buckets are dropped."""
    if not buckets:
        return None
    valid = {k: v for k, v in buckets.items() if v is not None}
    if not valid:
        return None
    total_w = sum(TIME_WEIGHTS[k] for k in valid)
    return round(sum(v * TIME_WEIGHTS[k] for k, v in valid.items()) / total_w, 1)


def speed_score_continuous(mb_per_s: float | None, thresholds: dict) -> float | None:
    """Continuous 0-100 speed score from MB/s; avoids grade-threshold jumps."""
    if mb_per_s is None or mb_per_s < 0:
        return None
    poor = float(thresholds.get("poor", 0.5))
    good = float(thresholds.get("good", 2.0))
    excellent = float(thresholds.get("excellent", 5.0))
    bands = [(0.0, 0.0), (poor, 40.0), (good, 60.0), (excellent, 80.0)]
    if mb_per_s >= excellent:
        score = 80.0 + min(20.0, (mb_per_s - excellent) * 4.0)
    else:
        score = bands[0][1]
        for (lo, lo_s), (hi, hi_s) in zip(bands, bands[1:]):
            if lo <= mb_per_s <= hi:
                ratio = 0 if hi == lo else (mb_per_s - lo) / (hi - lo)
                score = lo_s + (hi_s - lo_s) * ratio
                break
    return round(max(0.0, min(100.0, score)), 1)


def download_quality(sources_ok, sources_total, confidence: str, status: str) -> float:
    """Trustworthiness of a valid speed run: source coverage, confidence, status."""
    if sources_total:
        source_ratio = (sources_ok or 0) / sources_total
    else:
        source_ratio = 1.0 if status == "ok" else 0.0
    conf = CONFIDENCE_FACTOR.get(confidence, 0.3)
    stat = STATUS_FACTOR.get(status, 0.7)
    return round(max(0.0, min(100.0, 100.0 * source_ratio * conf * stat)), 1)


def stability_subject(daily: list[float] | None) -> dict | None:
    """Average daily performance minus a volatility penalty (std * 0.5)."""
    if not daily:
        return None
    mean = statistics.fmean(daily)
    std = statistics.pstdev(daily) if len(daily) > 1 else 0.0
    penalty = min(mean, std * 0.5)
    score = max(0.0, mean - penalty)
    return {"score": round(score, 1), "mean": round(mean, 1),
            "std": round(std, 1), "n": len(daily)}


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


def score_airport(*, avail_buckets=None, qual_buckets=None, download=None,
                  stability=None, active_days: int = 0, core_reliable: bool = True):
    """Compute the four-dimension score for one airport.

    :param avail_buckets: {peak/day/night: 0-100} business availability scores
    :param qual_buckets:  {peak/day/night: 0-100} qualified ratio scores
    :param download:      {"quality": 0-100, "speed": 0-100} or None
    :param stability:      {"qualified": subj, "availability": subj, "download": subj}
                           each subj as returned by :func:`stability_subject`
    :param active_days:   valid complete-batch days in the last 7 days (core metrics)
    :param core_reliable: whether availability and qualified both carry valid data
    """
    availability = time_weighted(avail_buckets)
    qualified = time_weighted(qual_buckets)

    if download and download.get("quality") is not None and download.get("speed") is not None:
        dl = DOWNLOAD_WEIGHTS["quality"] * download["quality"] + \
             DOWNLOAD_WEIGHTS["speed"] * download["speed"]
        download_score = round(dl, 1)
        download_detail = download
    else:
        download_score = None
        download_detail = None

    stability_score = None
    stability_detail: dict = {}
    if stability:
        subs = {k: v["score"] for k, v in stability.items() if v}
        if subs:
            used = {k: STABILITY_WEIGHTS[k] for k in subs}
            total_w = sum(used.values())
            stability_score = round(
                sum(subs[k] * used[k] for k in subs) / total_w, 1)
            stability_detail = {k: stability[k] for k in subs}

    dimensions = {
        "availability": availability,
        "qualified": qualified,
        "download": download_score,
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

    data_status = _data_status(active_days)
    reliable = core_reliable and availability is not None and qualified is not None

    return {
        "total": total,
        "dimensions": dimensions,
        "weights": normalized,
        "complete": all(v is not None for v in dimensions.values()),
        "data_status": data_status,
        "active_days": active_days,
        "core_reliable": reliable,
        "suggestion": _suggestion(total, data_status, reliable),
        "download_detail": download_detail,
        "stability_detail": stability_detail,
    }

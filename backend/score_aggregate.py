"""Composition-root assembly for airport quality scores.

This layer reads across the detect / publish / speed chains and feeds the pure
scoring function in ``services.airport_score``. It is not one of the four
service chains: it exists to share the same aggregation between the dashboard
route and the post-detect snapshot hook.

Only score-enabled business tags feed the score; a tag may stay detection-only
(e.g. ChatGPT compatibility) without touching any dimension. Detection and
publishing themselves are untouched by the score switches.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from backend.database import db
from backend.publish import builder
from backend.services import airport_score
from backend.speed import speedtest

WINDOW_DAYS = 7


def _bucket(ts: str) -> str:
    """Local-time bucket: peak 17-24, day 08-17, night 00-08."""
    if not ts or len(ts) < 13:
        return "night"
    hour = int(ts[11:13])
    if 17 <= hour < 24:
        return "peak"
    if 8 <= hour < 17:
        return "day"
    return "night"


def _day(ts: str) -> str:
    return (ts or "")[:10]


def _cutoff() -> str:
    return (datetime.now().astimezone() - timedelta(days=WINDOW_DAYS)
            ).strftime("%Y-%m-%d %H:%M:%S")


_COMPLETE_BATCH = ("b.status = 'complete' AND b.target_count > 0 "
                   "AND b.processed_count >= b.target_count")

# Speed-run failures attributable to the node itself. source_unavailable /
# engine_error are infrastructure failures, never node anomalies; they are
# skipped so an older usable run of the same node still counts.
_NODE_FAILED = ("node_error", "failed")
_USABLE_RUN = ("ok", "partial") + _NODE_FAILED


def _score_group_weights() -> dict[int, float]:
    """gid -> internal performance weight, score-enabled tags only."""
    rows = db.rows(
        "SELECT id, ident FROM test_groups WHERE enabled=1 AND score_enabled=1 "
        "ORDER BY sort_order, id")
    weights = airport_score.address_weights([r["ident"] for r in rows])
    return {r["id"]: weights[r["ident"]] for r in rows}


def _detect_rows(cutoff: str, gids: dict[int, float]) -> list[dict]:
    if not gids:
        return []
    rows = db.rows(
        f"""SELECT n.airport_id AS aid, r.node_id, r.group_id, r.ok, r.latency_ms, r.ts
            FROM results r
            JOIN batches b ON b.id = r.batch_id
            JOIN nodes n ON n.id = r.node_id
            WHERE r.ts >= ? AND {_COMPLETE_BATCH}""", (cutoff,))
    return [r for r in rows if r["aid"] is not None and r["group_id"] in gids]


def _aggregate_performance(rows: list[dict], gids: dict[int, float]) -> tuple[dict, dict]:
    """Per-node address-weighted quality inside each time bucket.

    A node missing some addresses renormalizes over the addresses it actually
    has; nodes remain equal-weighted inside the bucket.
    """
    raw: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(list))))
    for r in rows:
        raw[r["aid"]][_bucket(r["ts"])][r["node_id"]][r["group_id"]].append(
            (bool(r["ok"]), r["latency_ms"]))
    buckets: dict = defaultdict(dict)
    for aid, per_bucket in raw.items():
        for bucket, nodes in per_bucket.items():
            scores = []
            for per_group in nodes.values():
                weighted = [(gids[gid], airport_score.quality_score(
                    airport_score.node_performance(recs)))
                    for gid, recs in per_group.items()]
                weighted = [(w, q) for w, q in weighted if q is not None]
                if not weighted:
                    continue
                total_w = sum(w for w, _ in weighted)
                scores.append(sum(w * q for w, q in weighted) / total_w)
            buckets[aid][bucket] = scores
    return buckets, raw


def _aggregate_stability(rows: list[dict]) -> tuple[dict, dict, dict]:
    """7-day anomaly ratios: days equal-weighted inside a node, nodes inside a bucket."""
    raw: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0]))))
    days: dict = defaultdict(set)
    for r in rows:
        cell = raw[r["aid"]][_bucket(r["ts"])][r["node_id"]][_day(r["ts"])]
        cell[1] += 1
        if not r["ok"]:
            cell[0] += 1
        days[r["aid"]].add(_day(r["ts"]))
    buckets: dict = defaultdict(dict)
    for aid, per_bucket in raw.items():
        for bucket, nodes in per_bucket.items():
            rates = []
            for per_day in nodes.values():
                daily = [f / t for f, t in per_day.values() if t]
                if daily:
                    rates.append(sum(daily) / len(daily))
            buckets[aid][bucket] = rates
    return buckets, raw, days


def _aggregate_download(node_airport: dict, excluded: set[int]) -> tuple[dict, dict]:
    """Latest usable run per node within 7 days; excluded airports drop out."""
    thresholds = speedtest.grade_thresholds()
    rows = db.rows(
        f"""SELECT id, node_id, status, mb_per_s, multi_mbps, finished_at
            FROM speed_runs
            WHERE finished_at >= ? AND status IN ({','.join('?' * len(_USABLE_RUN))})
            ORDER BY id""", (_cutoff(), *_USABLE_RUN))
    latest: dict[int, tuple[int, dict]] = {}
    for row in rows:
        aid = node_airport.get(row["node_id"])
        if aid is None or aid in excluded:
            continue
        latest[row["node_id"]] = (aid, row)

    buckets: dict = defaultdict(lambda: defaultdict(list))
    grades: dict = defaultdict(Counter)
    for aid, row in latest.values():
        if row["status"] in _NODE_FAILED:
            stat = airport_score.download_node(None, True)
            grades[aid]["failed"] += 1
        else:
            mb = row["mb_per_s"]
            if mb is None and row["multi_mbps"] is not None:
                mb = float(row["multi_mbps"]) / 8
            grade = speedtest.grade_for(
                float(mb) if mb is not None else None, thresholds).get("key")
            stat = airport_score.download_node(grade, False)
            if stat is None:
                continue  # no usable speed: missing, never success
            grades[aid][grade] += 1
        buckets[aid][_bucket(row["finished_at"])].append(
            airport_score.quality_score(stat))
    return buckets, grades


def _tier(latency_ms: int) -> str:
    for upper, key in ((100, "le100"), (250, "le250"),
                       (500, "le500"), (1000, "le1000")):
        if latency_ms <= upper:
            return key
    return "gt1000"


def _performance_detail(raw: dict) -> dict | None:
    if not raw:
        return None
    records = fails = 0
    nodes = set()
    tiers: Counter = Counter()
    for per_bucket in raw.values():
        for nid, per_group in per_bucket.items():
            nodes.add(nid)
            for recs in per_group.values():
                for ok, lat in recs:
                    records += 1
                    if not ok:
                        fails += 1
                    elif lat is not None:
                        tiers[_tier(lat)] += 1
    return {"records": records, "fails": fails, "nodes": len(nodes),
            "anomaly": round(fails / records * 100, 1) if records else 0.0,
            "tiers": dict(tiers)}


def _stability_detail(raw: dict, days: set) -> dict | None:
    if not raw:
        return None
    records = fails = 0
    nodes = set()
    buckets: dict = {}
    for bucket, per_bucket in raw.items():
        b_records = b_fails = 0
        for nid, per_day in per_bucket.items():
            nodes.add(nid)
            for f, t in per_day.values():
                fails += f
                records += t
                b_fails += f
                b_records += t
        buckets[bucket] = {
            "records": b_records, "fails": b_fails,
            "anomaly": round(b_fails / b_records * 100, 1) if b_records else 0.0,
        }
    return {"records": records, "fails": fails, "nodes": len(nodes),
            "days": len(days),
            "anomaly": round(fails / records * 100, 1) if records else 0.0,
            "buckets": buckets}


def _download_detail(grades: Counter) -> dict | None:
    if not grades:
        return None
    total = sum(grades.values())
    failed = grades.get("failed", 0)
    return {"grades": {k: grades.get(k, 0)
                       for k, _ in airport_score.GRADE_WEIGHTS},
            "failed": failed, "nodes": total,
            "anomaly": round(failed / total * 100, 1) if total else 0.0}


def _speed_status(excluded: set[int], counters: dict[int, Counter], aid: int) -> str:
    if aid in excluded:
        return "excluded"
    counter = counters.get(aid)
    if not counter:
        return "pending"
    if counter.get("ok"):
        return "normal"
    if counter.get("source_failed"):
        return "source_failed"
    if counter.get("error"):
        return "error"
    if counter.get("stale"):
        return "stale"
    return "pending"


def compute_airport_scores() -> list[dict]:
    """Aggregate raw signals and compute the score for every airport.

    The returned list is ranked by total score, highest first; airports with
    no usable score sink to the bottom.
    """
    results = builder.latest_results()
    selected, _stats = builder.collect_nodes()

    airports_rows = db.rows(
        """SELECT a.id, a.name, a.enabled, a.node_count, a.last_status
           FROM airports a ORDER BY a.id""")
    node_airport = {r["id"]: r["airport_id"]
                    for r in db.rows("SELECT id, airport_id FROM nodes")}

    published_by_airport: Counter = Counter(n["airport_id"] for n in selected)
    available_nodes = {nid for nid, per in results.items()
                       if any(v["ok"] for v in per.values())}
    available_by_airport: Counter = Counter()
    for nid in available_nodes:
        aid = node_airport.get(nid)
        if aid is not None:
            available_by_airport[aid] += 1

    excluded_airports = {r["id"] for r in db.rows(
        "SELECT id, speed_excluded FROM airports") if r["speed_excluded"]}

    gids = _score_group_weights()
    rows = _detect_rows(_cutoff(), gids)
    perf_buckets, perf_raw = _aggregate_performance(rows, gids)
    stab_buckets, stab_raw, stab_days = _aggregate_stability(rows)
    dl_buckets, dl_grades = _aggregate_download(node_airport, excluded_airports)

    speeds = speedtest.speed_map()
    speed_status_by_airport: dict[int, Counter] = defaultdict(Counter)
    for nid, state in speeds.items():
        aid = node_airport.get(nid)
        if aid is None:
            continue
        speed_status_by_airport[aid][state.get("status", "pending")] += 1

    airport_list = []
    for a in airports_rows:
        # Disabled airports leave the pool and drop out of the score view; their
        # historical results/snapshots are kept by the maintenance TTL, not deleted.
        if not a["enabled"]:
            continue
        aid = a["id"]
        days = stab_days.get(aid, set())

        score = airport_score.score_airport(
            perf_buckets=perf_buckets.get(aid),
            download_buckets=dl_buckets.get(aid),
            stability_buckets=stab_buckets.get(aid),
            active_days=len(days),
        )
        score["performance_detail"] = _performance_detail(perf_raw.get(aid))
        score["download_detail"] = _download_detail(dl_grades.get(aid))
        score["stability_detail"] = _stability_detail(stab_raw.get(aid), days)

        airport_list.append({
            "id": aid, "name": a["name"], "enabled": bool(a["enabled"]),
            "pool_count": a["node_count"], "node_count": a["node_count"],
            "last_status": a["last_status"],
            "available_count": available_by_airport.get(aid, 0),
            "published_count": published_by_airport.get(aid, 0),
            "speed_status": _speed_status(excluded_airports, speed_status_by_airport, aid),
            "score": score,
        })

    airport_list.sort(
        key=lambda x: (x["score"]["total"] is None, -(x["score"]["total"] or 0)))
    return airport_list


def record_score_snapshot(batch_id: int | None = None, ts: str | None = None) -> None:
    """Persist the current per-airport scores for the trend chart."""
    entries = compute_airport_scores()
    stamp = ts or db.now()
    for entry in entries:
        score = entry["score"]
        dim = score["dimensions"]
        db.execute(
            """INSERT OR REPLACE INTO score_history
               (ts, batch_id, airport_id, total, performance,
                download, stability, complete)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (stamp, batch_id, entry["id"], score["total"], dim["performance"],
             dim["download"], dim["stability"],
             1 if score["complete"] else 0),
        )


def score_trend(days: int = 7) -> dict:
    """Historical total scores grouped by airport, oldest first."""
    cutoff = (datetime.now().astimezone() - timedelta(days=days)
              ).strftime("%Y-%m-%d %H:%M:%S")
    rows = db.rows(
        """SELECT ts, airport_id, total FROM score_history
           WHERE ts >= ? ORDER BY ts, id""", (cutoff,))
    meta = {r["id"]: r for r in db.rows("SELECT id, name, enabled FROM airports")}
    # Only currently enabled airports appear in the trend; disabled ones keep their
    # historical snapshots until the TTL cleanup, they are just not rendered.
    enabled_ids = {aid for aid, r in meta.items() if r["enabled"]}

    points: dict[str, dict] = {}
    for row in rows:
        aid = row["airport_id"]
        if aid not in enabled_ids or row["total"] is None:
            continue
        point = points.setdefault(row["ts"], {"ts": row["ts"], "scores": {}})
        point["scores"][str(aid)] = row["total"]

    airport_ids = sorted({aid for p in points.values() for aid in p["scores"]})
    airports = [{"id": aid, "name": meta[int(aid)]["name"]} for aid in airport_ids]
    return {"airports": airports, "points": list(points.values())}
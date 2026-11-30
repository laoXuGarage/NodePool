"""Composition-root assembly for airport quality scores.

This layer reads across the detect / publish / speed chains and feeds the pure
scoring function in ``services.airport_score``. It is not one of the four
service chains: it exists to share the same aggregation between the dashboard
route and the post-detect snapshot hook.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from backend.database import db
from backend.publish import builder
from backend.services import airport_score
from backend.speed import speedtest


def _stability_by_airport() -> dict[int, float]:
    """Mean publish ratio over the recent completed batches, per airport."""
    complete_history = builder.share_history(days=7, complete_only=True)
    ratios: dict[int, list[float]] = defaultdict(list)
    for point in complete_history:
        for aid_str, snap in point["airports"].items():
            pool = snap["pool_count"]
            if pool:
                ratios[int(aid_str)].append(snap["published_count"] / pool * 100)
    return {aid: round(sum(v) / len(v), 1) for aid, v in ratios.items()}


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

    pass_by_airport: Counter = Counter()
    check_by_airport: Counter = Counter()
    for nid, per in results.items():
        aid = node_airport.get(nid)
        if aid is None:
            continue
        for res in per.values():
            check_by_airport[aid] += 1
            if res["ok"]:
                pass_by_airport[aid] += 1

    speeds = speedtest.speed_map()
    excluded_airports = {r["id"] for r in db.rows(
        "SELECT id, speed_excluded FROM airports") if r["speed_excluded"]}
    download_by_airport: dict[int, list[float]] = defaultdict(list)
    speed_status_by_airport: dict[int, Counter] = defaultdict(Counter)
    for nid, state in speeds.items():
        aid = node_airport.get(nid)
        if aid is None:
            continue
        status = state.get("status", "pending")
        speed_status_by_airport[aid][status] += 1
        if status == "ok" and state.get("grade") in airport_score.GRADE_SCORE:
            download_by_airport[aid].append(airport_score.GRADE_SCORE[state["grade"]])

    stability_by_airport = _stability_by_airport()

    airport_list = []
    for a in airports_rows:
        aid = a["id"]
        pool = a["node_count"]
        published = published_by_airport.get(aid, 0)
        qualified_ratio = round(published / pool * 100, 1) if pool else None
        stability = stability_by_airport.get(aid, qualified_ratio)
        score = airport_score.score_airport(
            node_count=pool,
            pass_count=pass_by_airport.get(aid, 0),
            check_count=check_by_airport.get(aid, 0),
            published_count=published,
            download_scores=download_by_airport.get(aid, []),
            stability_score=stability,
        )
        airport_list.append({
            "id": aid, "name": a["name"], "enabled": bool(a["enabled"]),
            "pool_count": pool, "node_count": pool,
            "last_status": a["last_status"],
            "available_count": available_by_airport.get(aid, 0),
            "published_count": published,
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
               (ts, batch_id, airport_id, total, availability, qualified,
                download, stability, complete)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (stamp, batch_id, entry["id"], score["total"], dim["availability"],
             dim["qualified"], dim["download"], dim["stability"],
             1 if score["complete"] else 0),
        )


def score_trend(days: int = 7) -> dict:
    """Historical total scores grouped by airport, oldest first."""
    cutoff = (datetime.now().astimezone() - timedelta(days=days)
              ).strftime("%Y-%m-%d %H:%M:%S")
    rows = db.rows(
        """SELECT ts, airport_id, total FROM score_history
           WHERE ts >= ? ORDER BY ts, id""", (cutoff,))
    names = {str(r["id"]): r["name"] for r in db.rows("SELECT id, name FROM airports")}

    points: dict[str, dict] = {}
    for row in rows:
        point = points.setdefault(row["ts"], {"ts": row["ts"], "scores": {}})
        if row["total"] is not None:
            point["scores"][str(row["airport_id"])] = row["total"]

    airport_ids = sorted({aid for p in points.values() for aid in p["scores"]})
    airports = [{"id": aid, "name": names.get(aid, f"#{aid}")} for aid in airport_ids]
    return {"airports": airports, "points": list(points.values())}

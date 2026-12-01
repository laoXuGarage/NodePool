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


def _ratio_buckets(raw: dict | None) -> dict | None:
    """{bucket: [passed, checked]} -> {bucket: 0-100 ratio}."""
    if not raw:
        return None
    out = {}
    for bucket, (passed, checked) in raw.items():
        if checked:
            out[bucket] = round(passed / checked * 100, 1)
    return out or None


def _daily_ratios(raw: dict | None) -> list[float]:
    """{day: [passed, checked]} -> [daily 0-100 ratios]."""
    if not raw:
        return []
    return [round(passed / checked * 100, 1)
            for passed, checked in raw.values() if checked]


def _aggregate_availability(node_airport: dict) -> tuple[dict, dict]:
    """Business availability: time buckets and daily series over complete batches."""
    buckets: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    daily: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    rows = db.rows(
        f"""SELECT n.airport_id AS aid, r.ok, r.ts
            FROM results r
            JOIN batches b ON b.id = r.batch_id
            JOIN nodes n ON n.id = r.node_id
            WHERE r.ts >= ? AND {_COMPLETE_BATCH}""", (_cutoff(),))
    for row in rows:
        aid = row["aid"]
        if aid is None:
            continue
        b = _bucket(row["ts"])
        buckets[aid][b][1] += 1
        if row["ok"]:
            buckets[aid][b][0] += 1
        d = daily[aid][_day(row["ts"])]
        d[1] += 1
        if row["ok"]:
            d[0] += 1
    return buckets, daily


def _aggregate_qualified() -> tuple[dict, dict]:
    """Publish qualification: time buckets and daily series over complete batches."""
    buckets: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    daily: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    rows = db.rows(
        f"""SELECT h.airport_id AS aid, h.pool_count, h.published_count, h.ts
            FROM share_history h
            JOIN batches b ON b.id = h.batch_id
            WHERE h.ts >= ? AND {_COMPLETE_BATCH}""", (_cutoff(),))
    for row in rows:
        aid = row["aid"]
        if not row["pool_count"]:
            continue
        b = _bucket(row["ts"])
        buckets[aid][b][1] += row["pool_count"]
        buckets[aid][b][0] += row["published_count"]
        d = daily[aid][_day(row["ts"])]
        d[1] += row["pool_count"]
        d[0] += row["published_count"]
    return buckets, daily


def _aggregate_download(node_airport: dict) -> tuple[dict, dict]:
    """Valid evening-peak speed runs: current quality/speed and daily speed series."""
    thresholds = speedtest.grade_thresholds()
    latest: dict[int, dict] = {}
    daily: dict[int, list[float]] = defaultdict(list)
    rows = db.rows(
        """SELECT node_id, status, confidence, mb_per_s, sources_ok, sources_total,
                  finished_at, id
            FROM speed_runs
            WHERE finished_at >= ? AND status IN ('ok','partial')
              AND mb_per_s IS NOT NULL""", (_cutoff(),))
    for row in rows:
        aid = node_airport.get(row["node_id"])
        if aid is None:
            continue
        finished = row["finished_at"] or ""
        # Download relies on evening-peak valid data; no daytime/nighttime fiction.
        if _bucket(finished) != "peak":
            continue
        speed = airport_score.speed_score_continuous(float(row["mb_per_s"]), thresholds)
        quality = airport_score.download_quality(
            row["sources_ok"], row["sources_total"],
            row["confidence"] or "none", row["status"])
        daily[aid].append(speed)
        prev = latest.get(row["node_id"])
        if prev is None or row["id"] > prev["id"]:
            latest[row["node_id"]] = {"aid": aid, "quality": quality, "speed": speed}

    current: dict[int, list[dict]] = defaultdict(list)
    for run in latest.values():
        current[run["aid"]].append({"quality": run["quality"], "speed": run["speed"]})
    return current, daily


def _core_days(aid: int, avail_daily: dict, qual_daily: dict) -> int:
    """Days where both core metrics (availability and qualified) have a complete record."""
    a = {d for d, v in avail_daily.get(aid, {}).items() if v[1]}
    q = {d for d, v in qual_daily.get(aid, {}).items() if v[1]}
    return len(a & q)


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

    avail_buckets_raw, avail_daily_raw = _aggregate_availability(node_airport)
    qual_buckets_raw, qual_daily_raw = _aggregate_qualified()
    download_current, download_daily = _aggregate_download(node_airport)

    speeds = speedtest.speed_map()
    excluded_airports = {r["id"] for r in db.rows(
        "SELECT id, speed_excluded FROM airports") if r["speed_excluded"]}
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
        pool = a["node_count"]
        published = published_by_airport.get(aid, 0)

        avail_buckets = _ratio_buckets(avail_buckets_raw.get(aid))
        qual_buckets = _ratio_buckets(qual_buckets_raw.get(aid))

        dl_runs = download_current.get(aid)
        if dl_runs:
            download = {
                "quality": round(sum(r["quality"] for r in dl_runs) / len(dl_runs), 1),
                "speed": round(sum(r["speed"] for r in dl_runs) / len(dl_runs), 1),
            }
        else:
            download = None

        stability = {
            "qualified": airport_score.stability_subject(_daily_ratios(qual_daily_raw.get(aid))),
            "availability": airport_score.stability_subject(_daily_ratios(avail_daily_raw.get(aid))),
            "download": airport_score.stability_subject(download_daily.get(aid)),
        }

        score = airport_score.score_airport(
            avail_buckets=avail_buckets,
            qual_buckets=qual_buckets,
            download=download,
            stability=stability,
            active_days=_core_days(aid, avail_daily_raw, qual_daily_raw),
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

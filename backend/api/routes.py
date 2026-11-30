"""HTTP API aggregation."""
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends

from backend.api import auth
from backend.api.deps import protected
from backend.api.routers import (airports, auth as auth_router, detect, groups, nodes,
                                 publish, settings as settings_router, speed, sub, system)
from backend.database import db
from backend.detect import service as detect_service
from backend.publish import builder
from backend.services import airport_score
from backend.services import runtime_state
from backend.speed import speedtest

api = APIRouter(prefix="/api")

api.include_router(auth_router.router)
api.include_router(airports.router)
api.include_router(groups.router)
api.include_router(nodes.router)
api.include_router(detect.router)
api.include_router(publish.router)
api.include_router(settings_router.router)
api.include_router(speed.router)
api.include_router(system.router)

sub_router = APIRouter()
sub_router.include_router(sub.router)


@api.get("/runtime", dependencies=protected)
async def runtime():
    return detect_service.state.as_dict()


@api.get("/dashboard", dependencies=protected)
async def dashboard(days: int = 7):
    pool = ("SELECT COUNT(*) AS c FROM nodes n JOIN airports a ON a.id=n.airport_id "
            "WHERE a.enabled=1")
    nodes_total = db.row(pool)["c"]
    results = builder.latest_results()
    # A node is "available" when at least one business passed its newest result.
    available_nodes = {nid for nid, per in results.items()
                       if any(v["ok"] for v in per.values())}
    available = len(available_nodes)
    unavailable = max(0, nodes_total - available)
    selected, stats = builder.collect_nodes()

    airports_rows = db.rows(
        """SELECT a.id, a.name, a.enabled, a.node_count, a.last_status
           FROM airports a ORDER BY a.id""")
    published_by_airport: dict[int, int] = {}
    available_by_airport: dict[int, int] = {}
    for node in selected:
        published_by_airport[node["airport_id"]] = published_by_airport.get(node["airport_id"], 0) + 1
    node_airport = {r["id"]: r["airport_id"] for r in db.rows("SELECT id, airport_id FROM nodes")}
    for nid in available_nodes:
        aid = node_airport.get(nid)
        if aid is not None:
            available_by_airport[aid] = available_by_airport.get(aid, 0) + 1

    # 业务检测通过 / 判定计数（按机场）
    pass_by_airport: dict[int, int] = Counter()
    check_by_airport: dict[int, int] = Counter()
    for nid, per in results.items():
        aid = node_airport.get(nid)
        if aid is None:
            continue
        for res in per.values():
            check_by_airport[aid] += 1
            if res["ok"]:
                pass_by_airport[aid] += 1

    # 下载能力：仅纳入有效测速节点的等级分；排除 / 待测 / 失败不计分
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

    # 长期稳定性：近 7 轮完整批次快照的合格率均值；无历史则回退当前合格率
    complete_history = builder.share_history(days=7, complete_only=True)
    hist_ratio_by_airport: dict[int, list[float]] = defaultdict(list)
    for point in complete_history:
        for aid_str, snap in point["airports"].items():
            pool = snap["pool_count"]
            if pool:
                hist_ratio_by_airport[int(aid_str)].append(snap["published_count"] / pool * 100)
    stability_by_airport = {
        aid: round(sum(v) / len(v), 1) for aid, v in hist_ratio_by_airport.items()
    }

    groups = db.rows("SELECT id, name, ident, sort_order FROM test_groups WHERE enabled=1 "
                     "ORDER BY sort_order, id")
    group_pass: dict[int, int] = {}
    for gid in (g["id"] for g in groups):
        group_pass[gid] = sum(1 for per in results.values()
                              if per.get(gid, {}).get("ok"))
    history = builder.share_history(max(days if days in (1, 7, 30) else 7, 7))
    logs = db.rows("SELECT * FROM logs ORDER BY id DESC LIMIT 12")
    last_batch = db.row("SELECT * FROM batches ORDER BY id DESC LIMIT 1")

    def _speed_status(aid: int) -> str:
        if aid in excluded_airports:
            return "excluded"
        counter = speed_status_by_airport.get(aid)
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

    airport_list = []
    for a in airports_rows:
        aid = a["id"]
        pool = a["node_count"]
        published = published_by_airport.get(aid, 0)
        qualified_ratio = round(published / pool * 100, 1) if pool else None
        # 无历史轮次时，稳定性回退当前合格率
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
            "speed_status": _speed_status(aid),
            "score": score,
        })
    enabled_airports = [a for a in airports_rows if a["enabled"]]
    return {
        "nodes_total": nodes_total,
        "nodes_available": available,
        "nodes_qualified": len(selected),
        "nodes_unavailable": unavailable,
        "nodes_unknown": 0,
        "selected": len(selected),
        "skip": stats.get("skipped", {}),
        "runtime": detect_service.state.as_dict(),
        "fetch": {"fetching": len(runtime_state.fetching()), "error": 0,
                  "ok": len(enabled_airports), "total": len(airports_rows)},
        "batch": last_batch,
        "group_summary": {
            "count": len(groups),
            "hits": len(results),
            "passed": sum(group_pass.values()),
        },
        "airports": airport_list,
        "airport_list": airport_list,
        "groups": [{"id": g["id"], "name": g["name"], "ident": g["ident"],
                    "passed": group_pass.get(g["id"], 0)} for g in groups],
        "share_history": history,
        "history": history,
        "logs": logs,
        "last_batch": last_batch,
    }

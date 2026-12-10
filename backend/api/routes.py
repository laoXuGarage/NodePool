"""HTTP API aggregation."""
from fastapi import APIRouter, Depends

from backend.api import auth
from backend.api.deps import protected
from backend.api.routers import (airports, auth as auth_router, detect, groups, nodes,
                                 publish, settings as settings_router, speed, sub, system)
from backend import config, score_aggregate
from backend.database import db
from backend.detect import service as detect_service
from backend.publish import builder
from backend.services import runtime_state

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


def premium_node_count(pool_ids: set, results: dict, threshold_ms: int) -> int:
    """优质节点数：启用机场内、最近一轮有通过业务、且通过业务平均延迟 ≤ 阈值。"""
    count = 0
    for nid, per in results.items():
        if nid not in pool_ids:
            continue
        lat = [v["latency_ms"] for v in per.values()
               if v["ok"] and v["latency_ms"] is not None]
        if lat and sum(lat) / len(lat) <= threshold_ms:
            count += 1
    return count


@api.get("/dashboard", dependencies=protected)
async def dashboard(days: int = 7):
    pool_ids = {r["id"] for r in db.rows(
        "SELECT n.id FROM nodes n JOIN airports a ON a.id=n.airport_id WHERE a.enabled=1")}
    nodes_total = len(pool_ids)
    results = builder.latest_results()
    # A node is "available" when at least one business passed its newest result.
    available_nodes = {nid for nid, per in results.items()
                       if any(v["ok"] for v in per.values())}
    available = len(available_nodes)
    unavailable = max(0, nodes_total - available)
    # 优质节点：启用机场内、最近一轮有通过业务、且通过业务平均延迟 ≤ 阈值。
    premium = premium_node_count(pool_ids, results, config.PREMIUM_LATENCY_MS)
    selected, stats = builder.collect_nodes()

    airports_rows = db.rows(
        """SELECT a.id, a.name, a.enabled, a.node_count, a.last_status
           FROM airports a ORDER BY a.id""")
    airport_list = score_aggregate.compute_airport_scores()

    groups = db.rows("SELECT id, name, ident, sort_order FROM test_groups WHERE enabled=1 "
                     "ORDER BY sort_order, id")
    group_pass: dict[int, int] = {}
    for gid in (g["id"] for g in groups):
        group_pass[gid] = sum(1 for per in results.values()
                              if per.get(gid, {}).get("ok"))
    history = builder.share_history(max(days if days in (1, 7, 30) else 7, 7))
    logs = db.rows("SELECT * FROM logs ORDER BY id DESC LIMIT 12")
    last_batch = db.row("SELECT * FROM batches ORDER BY id DESC LIMIT 1")

    enabled_airports = [a for a in airports_rows if a["enabled"]]
    return {
        "nodes_total": nodes_total,
        "nodes_premium": premium,
        "nodes_qualified": len(selected),
        "nodes_unavailable": unavailable,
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
        "score_trend": score_aggregate.score_trend(
            max(days if days in (1, 7, 30) else 7, 7)),
        "logs": logs,
        "last_batch": last_batch,
    }

"""HTTP API aggregation."""
from fastapi import APIRouter, Depends

from backend.api import auth
from backend.api.deps import protected
from backend.api.routers import (airports, auth as auth_router, detect, groups, nodes,
                                 publish, settings as settings_router, speed, sub, system)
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

    groups = db.rows("SELECT id, name, ident, sort_order FROM test_groups WHERE enabled=1 "
                     "ORDER BY sort_order, id")
    group_pass: dict[int, int] = {}
    for gid in (g["id"] for g in groups):
        group_pass[gid] = sum(1 for per in results.values()
                              if per.get(gid, {}).get("ok"))
    history = builder.share_history(max(days if days in (1, 7, 30) else 7, 7))
    logs = db.rows("SELECT * FROM logs ORDER BY id DESC LIMIT 12")
    last_batch = db.row("SELECT * FROM batches ORDER BY id DESC LIMIT 1")

    airport_list = [
        {"id": a["id"], "name": a["name"], "enabled": bool(a["enabled"]),
         "pool_count": a["node_count"], "node_count": a["node_count"],
         "last_status": a["last_status"],
         "available_count": available_by_airport.get(a["id"], 0),
         "published_count": published_by_airport.get(a["id"], 0)}
        for a in airports_rows
    ]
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

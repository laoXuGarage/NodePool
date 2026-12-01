"""Download-speed endpoints. Speed judging is an independent chain over the pool."""
from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import protected
from backend.database import db
from backend.fetch import service as fetch_service
from backend.models.schemas import SpeedSourcePatch, SpeedTestIn
from backend.services.runtime_gate import gate
from backend.speed import speedtest
from backend.speed.queue import queue, schedule_state

router = APIRouter(prefix="/speed")


def _speed_guard():
    if db.get("speed_enabled", "1") != "1":
        raise HTTPException(status_code=403, detail="下载测速模块已停用")


@router.get("/overview", dependencies=protected)
async def speed_overview():
    # The speed scope list mirrors the active subscription: disabled airports
    # left the pool and must not appear here; their data is kept by the TTL.
    airports = [{"id": a["id"], "name": a["name"], "enabled": bool(a["enabled"]),
                 "speed_excluded": bool(a.get("speed_excluded"))}
                for a in fetch_service.all_airports(enabled_only=True)]
    return {**speedtest.overview(), "items": speedtest.list_sources(),
            "queue": queue.snapshot(), "schedule": schedule_state(),
            "work": gate.snapshot(), "airports": airports}


@router.get("/sources", dependencies=protected)
async def speed_sources():
    return {"items": speedtest.list_sources(), "settings": speedtest._settings()}


@router.get("/queue", dependencies=protected)
async def speed_queue_status():
    return {"queue": queue.snapshot(), "schedule": schedule_state(), "work": gate.snapshot()}


@router.get("/nodes", dependencies=protected)
async def speed_node_list():
    states = speedtest.speed_map()
    rows = db.rows(
        """SELECT n.id, n.raw_name, a.name AS airport_name, a.enabled AS airport_enabled,
                  a.speed_excluded
           FROM nodes n JOIN airports a ON a.id=n.airport_id
           WHERE a.enabled=1 ORDER BY a.name, n.raw_name"""
    )
    items = []
    for row in rows:
        state = states.get(row["id"]) or {}
        base = f"{row['airport_name']}·{row['raw_name']}"
        items.append({
            "id": row["id"],
            "name": speedtest.apply_speed_prefix(base,
                                                 state.get("marker") or speedtest.PENDING_PREFIX),
            "airport": row["airport_name"],
            "excluded": bool(row["speed_excluded"]),
            "speed": state,
        })
    return {"items": items}


@router.patch("/sources/{source_id}", dependencies=protected)
async def speed_source_update(source_id: int, payload: SpeedSourcePatch):
    source = db.row("SELECT * FROM speed_sources WHERE id=?", (source_id,))
    if not source:
        raise HTTPException(status_code=404, detail="测速源不存在")
    data = payload.model_dump(exclude_unset=True)
    if "url" in data and data["url"]:
        if not data["url"].lower().startswith("https://"):
            raise HTTPException(status_code=400, detail="测速源必须是 HTTPS 地址")
        if db.row("SELECT id FROM speed_sources WHERE url=? AND id<>?",
                  (data["url"], source_id)):
            raise HTTPException(status_code=409, detail="该测速源地址已存在")
    for key, value in data.items():
        if value is None:
            continue
        db.execute(f"UPDATE speed_sources SET {key}=?, updated_at=? WHERE id=?",
                   (int(value) if isinstance(value, bool) else value, db.now(), source_id))
    if data.get("url") or data.get("enabled"):
        db.execute("UPDATE speed_sources SET health='unknown', range_ok=0, last_error=NULL "
                   "WHERE id=?", (source_id,))
    db.append_log("INFO", "测速", f"测速源 #{source_id} 配置已更新")
    return db.row("SELECT * FROM speed_sources WHERE id=?", (source_id,))


@router.post("/sources/check", dependencies=protected)
async def speed_source_check(payload: dict | None = None):
    ids = (payload or {}).get("source_ids") or []
    checks = await speedtest.check_sources([int(x) for x in ids] if ids else None)
    ok = len([c for c in checks if c["ok"]])
    db.append_log("INFO", "测速", f"测速源健康检查完成：{ok}/{len(checks)} 正常")
    return {"checks": checks, "ok": ok, "total": len(checks), "items": speedtest.list_sources()}


@router.post("/test", dependencies=protected)
async def speed_test_node(payload: SpeedTestIn):
    _speed_guard()
    try:
        job, _ = queue.enqueue(payload.node_id, "manual", source_ids=payload.source_ids)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    run = await queue.wait(job, timeout=90)
    if not run:
        raise HTTPException(status_code=500, detail="测速结果写入失败")
    return run


@router.post("/run/all", dependencies=protected)
async def speed_run_all():
    _speed_guard()
    ids = speedtest.eligible_node_ids()
    result = queue.enqueue_many(ids, "all")
    db.append_log("INFO", "测速", f"全部重新测速：{result['created']}/{len(ids)} 个节点入队")
    return {"ok": True, **result, "queue": queue.snapshot()}


@router.post("/run/new", dependencies=protected)
async def speed_run_new():
    _speed_guard()
    ids = speedtest.eligible_node_ids(new_only=True)
    result = queue.enqueue_many(ids, "new")
    db.append_log("INFO", "测速", f"新节点测速：{result['created']}/{len(ids)} 个节点入队")
    return {"ok": True, **result, "queue": queue.snapshot()}


@router.patch("/airports/{airport_id}", dependencies=protected)
async def speed_airport_exclusion(airport_id: int, payload: dict):
    airport = db.row("SELECT id, name, enabled FROM airports WHERE id=?", (airport_id,))
    if not airport:
        raise HTTPException(status_code=404, detail="机场不存在")
    if not airport["enabled"]:
        raise HTTPException(status_code=400, detail="机场已停用，不参与测速配置")
    if "speed_excluded" not in payload:
        raise HTTPException(status_code=400, detail="缺少 speed_excluded")
    excluded = bool(payload["speed_excluded"])
    db.execute("UPDATE airports SET speed_excluded=?, updated_at=? WHERE id=?",
               (1 if excluded else 0, db.now(), airport_id))
    db.append_log("INFO", "测速", f"机场「{airport['name']}」{'已排除测速' if excluded else '已恢复测速'}")
    return {"ok": True, "airport_id": airport_id, "speed_excluded": excluded}


@router.get("/node/{node_id}", dependencies=protected)
async def speed_node_history(node_id: int, limit: int = 10):
    if not db.row("SELECT id FROM nodes WHERE id=?", (node_id,)):
        raise HTTPException(status_code=404, detail="节点不存在")
    return {"node_id": node_id, "items": speedtest.node_history(node_id, limit)}

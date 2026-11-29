"""Detection batch control.

Detection only judges existing pool nodes; this endpoint never triggers a
pull, refresh or re-parse. A cleanly completed cycle republishes once through
the composition-root hook, the same way the scheduled job does.
"""
import asyncio

from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import protected
from backend.database import db
from backend.detect import service as detect_service
from backend.scheduler import manager

router = APIRouter(prefix="/run")

# Strong references to background detect tasks. asyncio only keeps weak refs to
# scheduled tasks; dropping the reference lets the GC collect the coroutine mid-
# run and cancel it. The done_callback releases the reference once it finishes.
_bg_tasks: set[asyncio.Task] = set()


async def _run_manual_detect() -> None:
    result = await detect_service.run_cycle(reason="manual")
    manager.republish_after_detect(result)


@router.post("", dependencies=protected)
async def run_cycle():
    state = detect_service.state
    if state.running or state.deferred:
        raise HTTPException(status_code=409, detail="检测正在运行或等待测速完成")
    if not db.row("SELECT COUNT(*) AS c FROM nodes n JOIN airports a ON a.id=n.airport_id"
                  " WHERE a.enabled=1")["c"]:
        raise HTTPException(status_code=409, detail="缓存池为空")
    task = asyncio.create_task(_run_manual_detect())
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)
    return {"ok": True, "started": True}


@router.post("/pause", dependencies=protected)
async def pause_cycle():
    res = detect_service.state.request_pause()
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res.get("error") or "操作失败")
    return res


@router.post("/resume", dependencies=protected)
async def resume_cycle():
    res = detect_service.state.request_resume()
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res.get("error") or "操作失败")
    return res


@router.post("/stop", dependencies=protected)
async def stop_cycle():
    res = detect_service.state.request_stop()
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res.get("error") or "操作失败")
    return res


@router.get("/runtime", dependencies=protected)
async def runtime():
    return detect_service.state.as_dict()

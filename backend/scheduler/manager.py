"""Scheduler: fetch, detect, speed chains plus maintenance.

Composition root only. Each job calls one chain's public entry point:

* ``job_fetch``   -> fetch chain (pull airports, write pool)
* ``job_detect``  -> detect chain (judge existing pool nodes); on a cleanly
                      completed cycle the scheduler republishes once
* ``job_speed``   -> speed queue owns its own evening-window schedule internally

The service chains never call each other; the scheduler (composition root)
wires only a single republish after a completed detect cycle. Publish never
forces a detection cycle or a pull.
"""
import asyncio
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from backend import score_aggregate
from backend.database import db
from backend.detect import service as detect_service
from backend.fetch import service as fetch_service
from backend.publish import builder
from backend.services import runtime_state

scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")


# ---------------------------------------------------------------------------- fetch
async def job_fetch() -> None:
    """Pull due airports. Never triggers detection or publishing."""
    due = fetch_service.due_airports()
    if not due:
        return
    sem = asyncio.Semaphore(3)

    async def one(airport: dict) -> None:
        async with sem:
            await runtime_state.add_fetching(airport["id"])
            try:
                await fetch_service.fetch_airport(airport, trigger="schedule")
            finally:
                await runtime_state.remove_fetching(airport["id"])

    await asyncio.gather(*(one(a) for a in due))


# ---------------------------------------------------------------------------- detect
async def job_detect() -> None:
    if detect_service.state.running:
        return
    interval = max(1, db.get_int("test_interval_minutes", 30))
    anchor = detect_service.state.last_cycle_at
    if anchor and (datetime.now() - anchor) < timedelta(minutes=interval):
        return
    try:
        result = await detect_service.run_cycle(reason="schedule")
    except Exception as exc:
        db.append_log("ERROR", "检测", f"检测周期异常退出：{exc}")
        return
    republish_after_detect(result)


def republish_after_detect(result: dict | None) -> None:
    """Composition-root hook: republish once after a cleanly completed cycle.

    Shared by the scheduled job and the manual detect API. Stopped/failed cycles
    keep the previous valid subscription untouched; a publish failure only logs.
    """
    if result and result.get("ok") and not result.get("stopped"):
        try:
            builder.publish(reason="detect-complete", batch_id=result.get("batch_id"))
        except Exception as exc:
            db.append_log("ERROR", "下发", f"检测完成后自动下发失败：{exc}")
            return
        try:
            score_aggregate.record_score_snapshot(batch_id=result.get("batch_id"))
        except Exception as exc:
            db.append_log("WARN", "仪表盘", f"评分历史写入失败：{exc}")


# ---------------------------------------------------------------------------- maintenance
async def job_maintenance() -> None:
    days = db.get_int("history_days", 30)
    cutoff = (datetime.now() - timedelta(days=max(7, min(days, 365)))).strftime("%Y-%m-%d %H:%M:%S")
    db.execute("DELETE FROM results WHERE ts < ?", (cutoff,))
    share_cutoff = (datetime.now() - timedelta(days=max(30, min(days, 365)))).strftime("%Y-%m-%d %H:%M:%S")
    db.execute("DELETE FROM share_history WHERE ts < ?", (share_cutoff,))
    db.execute("DELETE FROM score_history WHERE ts < ?", (share_cutoff,))
    db.execute("DELETE FROM fetch_logs WHERE ts < ?", (cutoff,))
    db.execute("DELETE FROM batches WHERE started_at < ?", (cutoff,))
    # Orphan result rows after a node is removed
    db.execute("DELETE FROM results WHERE node_id NOT IN (SELECT id FROM nodes)")
    db.append_log("INFO", "维护", f"已清理 {cutoff} 之前的历史记录")


def start_scheduler() -> None:
    if scheduler.running:
        return
    if db.get("test_on_start", "1") != "1":
        detect_service.state.last_cycle_at = datetime.now()
    scheduler.add_job(job_fetch, "interval", minutes=1, id="fetch", max_instances=1,
                      coalesce=True, next_run_time=datetime.now() + timedelta(seconds=10))
    scheduler.add_job(job_detect, "interval", minutes=1, id="detect", max_instances=1,
                      coalesce=True, next_run_time=datetime.now() + timedelta(seconds=40))
    scheduler.add_job(job_maintenance, "interval", hours=6, id="maintenance", max_instances=1)
    scheduler.start()
    db.append_log("INFO", "调度", "调度器已启动")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)

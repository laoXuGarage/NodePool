"""Scheduler: four independent chains plus maintenance.

Composition root only. Each job calls one chain's public entry point:

* ``job_fetch``   -> fetch chain (pull airports, write pool)
* ``job_detect``  -> detect chain (judge existing pool nodes)
* ``job_publish`` -> publish chain (render subscription from current results)
* ``job_speed``   -> speed queue owns its own evening-window schedule internally

The chains never call each other; the scheduler does not wire a pull after a
detect, nor a detect after a publish. Publish never forces a detection cycle.
"""
import asyncio
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from backend import config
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
        await detect_service.run_cycle(reason="schedule")
    except Exception as exc:
        db.append_log("ERROR", "检测", f"检测周期异常退出：{exc}")


# ---------------------------------------------------------------------------- publish
def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(str(value)[:19], fmt)
        except ValueError:
            continue
    return None


def next_publish_at(mode: str | None = None, hhmm: str | None = None,
                    interval: int | None = None, base: datetime | None = None) -> datetime | None:
    base = base or datetime.now()
    mode = (mode or db.get("sub_publish_mode", "time") or "time").strip().lower()
    if mode == "interval":
        minutes = max(5, interval if interval is not None else
                      db.get_int("sub_publish_interval_minutes", 180))
        return base + timedelta(minutes=minutes)
    value = hhmm or db.get("sub_publish_time", "04:30") or "04:30"
    try:
        hour, minute = (int(x) for x in value.split(":"))
    except ValueError:
        return None
    slot = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot <= base:
        slot += timedelta(days=1)
    return slot


async def job_publish() -> None:
    """Render the subscription from current DB state. Never runs a detection first."""
    if db.get("sub_publish_enabled", "0") != "1":
        return
    mode = (db.get("sub_publish_mode", "time") or "time").strip().lower()
    now = datetime.now()
    ts_fmt = "%Y-%m-%d %H:%M:%S"

    if mode == "interval":
        interval = max(5, db.get_int("sub_publish_interval_minutes", 180))
        next_at = _parse_ts(db.get("sub_publish_next_at"))
        if next_at is None:
            nxt = next_publish_at("interval", interval=interval, base=now)
            db.set_setting("sub_publish_next_at", nxt.strftime(ts_fmt))
            return
        if now < next_at:
            return
    else:
        hhmm = db.get("sub_publish_time", "04:30") or "04:30"
        try:
            hour, minute = (int(x) for x in hhmm.split(":"))
        except ValueError:
            return
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        offset = (now - target).total_seconds()
        if offset < 0 or offset > 900:
            return
        if db.get("sub_last_auto_publish") == now.strftime("%Y-%m-%d"):
            return

    if detect_service.state.running:
        db.append_log("WARN", "下发", "定时下发跳过：检测批次正在运行")
        return

    db.append_log("INFO", "下发", "定时开始重建订阅")
    try:
        builder.publish(reason="scheduled publish")
        db.append_log("INFO", "下发", "定时下发完成")
    except Exception as exc:
        db.append_log("ERROR", "下发", f"定时下发失败：{exc}")

    if mode == "interval":
        nxt = next_publish_at("interval", interval=interval, base=datetime.now())
    else:
        nxt = next_publish_at("time", hhmm=hhmm, base=datetime.now())
    if nxt:
        db.set_setting("sub_publish_next_at", nxt.strftime(ts_fmt))
    db.set_setting("sub_last_auto_publish", now.strftime("%Y-%m-%d"))
    db.set_setting("sub_last_auto_publish_at", now.strftime(ts_fmt))


# ---------------------------------------------------------------------------- maintenance
async def job_maintenance() -> None:
    days = db.get_int("history_days", 30)
    cutoff = (datetime.now() - timedelta(days=max(7, min(days, 365)))).strftime("%Y-%m-%d %H:%M:%S")
    db.execute("DELETE FROM results WHERE ts < ?", (cutoff,))
    share_cutoff = (datetime.now() - timedelta(days=max(30, min(days, 365)))).strftime("%Y-%m-%d %H:%M:%S")
    db.execute("DELETE FROM share_history WHERE ts < ?", (share_cutoff,))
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
    scheduler.add_job(job_publish, "interval", minutes=1, id="publish", max_instances=1,
                      coalesce=True, next_run_time=datetime.now() + timedelta(seconds=50))
    scheduler.add_job(job_maintenance, "interval", hours=6, id="maintenance", max_instances=1)
    scheduler.start()
    db.append_log("INFO", "调度", "调度器已启动")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)

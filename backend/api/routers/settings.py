"""Background settings read/write."""
import os

from fastapi import APIRouter, Depends, HTTPException

from backend import config
from backend.api.deps import protected
from backend.database import db
from backend.models.schemas import SettingsIn
from backend.scheduler import manager
from backend.testers import engine as engine_mod

router = APIRouter(prefix="/settings")

SETTING_KEYS = [
    "global_concurrency", "group_concurrency", "ip_concurrency", "subnet_concurrency",
    "request_interval_min_ms", "request_interval_max_ms", "test_timeout",
    "test_interval_minutes", "test_on_start", "history_days",
    "dispersion_mask", "detect_attempts", "detect_pass_min",
    "sub_publish_enabled", "sub_publish_time", "sub_publish_mode",
    "sub_publish_interval_minutes",
    "speed_enabled", "speed_primary_sources", "speed_connections", "speed_parallel_nodes", "speed_warmup_seconds",
    "speed_sample_seconds", "speed_connect_timeout", "speed_total_timeout",
    "speed_retry", "speed_schedule_enabled", "speed_timezone",
    "speed_window_start", "speed_window_end", "speed_schedule_every_days",
    "speed_traffic_limit_mb", "speed_result_ttl_days",
    "speed_grade_excellent", "speed_grade_good", "speed_grade_poor",
]


@router.get("", dependencies=protected)
async def get_settings():
    values = {key: db.get(key) for key in SETTING_KEYS}
    return {
        "settings": values,
        "system": {
            "version": config.VERSION,
            "data_dir": str(config.DATA_DIR),
            "db_path": str(config.DB_PATH),
            "engine": engine_mod.engine_manager.name,
            "engine_error": engine_mod.engine_manager.error,
            "db_size": os.path.getsize(config.DB_PATH) if config.DB_PATH.exists() else 0,
            "scheduler": manager.scheduler.running,
            "fetch_ua": config.HTTP_UA,
            "time": db.now(),
        },
    }


@router.patch("", dependencies=protected)
async def update_settings(payload: SettingsIn):
    data = payload.model_dump(exclude_unset=True)
    if any(k.startswith("speed_grade_") for k in data):
        values = []
        for key, default in (("excellent", 3), ("good", 1.5), ("poor", 0.5)):
            raw = data.get(f"speed_grade_{key}", db.get(f"speed_grade_{key}", str(default)))
            values.append(float(raw or default))
        if not (values[0] > values[1] > values[2] > 0):
            raise HTTPException(status_code=400, detail="速度阈值必须满足 优 > 良 > 差 > 0")
    if "speed_window_start" in data or "speed_window_end" in data:
        start = data.get("speed_window_start", db.get("speed_window_start"))
        end = data.get("speed_window_end", db.get("speed_window_end"))
        try:
            sh, sm = [int(x) for x in str(start).split(":")]
            eh, em = [int(x) for x in str(end).split(":")]
            if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="测速窗口时间格式必须为 HH:MM")
    for key, value in data.items():
        if value is None:
            continue
        if key == "dispersion_mask" and value not in (8, 16, 24, 32):
            raise HTTPException(status_code=400, detail="相似节点分散粒度只能是 8、16、24 或 32")
        db.set_setting(key, value)
    if "request_interval_min_ms" in data or "request_interval_max_ms" in data:
        if db.get_int("request_interval_max_ms") < db.get_int("request_interval_min_ms"):
            db.set_setting("request_interval_max_ms", db.get_int("request_interval_min_ms"))
    if any(k.startswith("sub_publish_") for k in data):
        nxt = None
        if db.get("sub_publish_enabled", "0") == "1":
            nxt = manager.next_publish_at()
        if nxt:
            db.set_setting("sub_publish_next_at", nxt.strftime("%Y-%m-%d %H:%M:%S"))
        else:
            db.execute("DELETE FROM settings WHERE key='sub_publish_next_at'")
    db.append_log("INFO", "设置", f"设置已更新，共 {len(data)} 项")
    return {"ok": True}

"""Logs, backup/restore and health check."""
import re
import shutil
import sqlite3
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse

from backend import config
from backend.api.deps import protected
from backend.database import db
from backend.scheduler import manager
from backend.testers import engine as engine_mod

router = APIRouter()


def _parse_version(value):
    """'v1.006' -> (1, 0, 6)；无法解析时返回 None。"""
    if not value:
        return None
    parts = []
    for chunk in re.split(r"[.\-_]", str(value).strip().lstrip("vV")):
        match = re.match(r"\d+", chunk)
        if match:
            parts.append(int(match.group()))
    return tuple(parts) if parts else None


def _is_newer(latest, current):
    """仅按版本号数字段比较：latest 是否高于 current。"""
    a, b = _parse_version(latest), _parse_version(current)
    if not a or not b:
        return False
    width = max(len(a), len(b))
    a += (0,) * (width - len(a))
    b += (0,) * (width - len(b))
    return a > b


@router.get("/logs", dependencies=protected)
async def logs(limit: int = 100, level: str | None = None, source: str | None = None):
    sql = "SELECT * FROM logs"
    where = []
    params: list = []
    if level:
        where.append("level=?")
        params.append(level.upper())
    if source:
        where.append("source=?")
        params.append(source)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(min(limit, 500))
    return db.rows(sql, params)


@router.post("/system/backup", dependencies=protected)
async def create_backup():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = config.BACKUP_DIR / f"nodepool-{stamp}.db"
    source = sqlite3.connect(str(config.DB_PATH))
    backup = sqlite3.connect(str(target))
    try:
        source.backup(backup)
    finally:
        backup.close()
        source.close()
    with open(config.BACKUP_DIR / "nodepool-latest.db", "wb") as fh:
        fh.write(target.read_bytes())
    db.append_log("INFO", "备份", f"已创建备份：{target.name}")
    return {"ok": True, "file": target.name, "size": target.stat().st_size}


@router.get("/system/backup/download", dependencies=protected)
async def download_backup():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = config.BACKUP_DIR / f"nodepool-{stamp}.db"
    source = sqlite3.connect(str(config.DB_PATH))
    backup = sqlite3.connect(str(target))
    try:
        source.backup(backup)
    finally:
        backup.close()
        source.close()
    return FileResponse(target, filename=target.name, media_type="application/octet-stream")


@router.post("/system/restore", dependencies=protected)
async def restore_backup(file: UploadFile = File(...)):
    tmp = config.BACKUP_DIR / "restore-upload.db"
    content = await file.read()
    if len(content) < 4096:
        raise HTTPException(status_code=400, detail="上传的备份文件过小")
    tmp.write_bytes(content)
    try:
        probe = sqlite3.connect(str(tmp))
        tables = {r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        probe.close()
    except sqlite3.DatabaseError as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="文件不是有效的 SQLite 数据库")
    if "nodes" not in tables or "airports" not in tables:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="这不是 NodePool 的备份文件")
    safety = config.BACKUP_DIR / f"pre-restore-{datetime.now():%Y%m%d-%H%M%S}.db"
    shutil.copy2(config.DB_PATH, safety)
    db.reset_connection()
    shutil.copy2(tmp, config.DB_PATH)
    tmp.unlink(missing_ok=True)
    db.init_db()
    db.append_log("WARN", "恢复", f"已从上传文件恢复数据库，原库备份在 {safety.name}")
    return {"ok": True, "safety_copy": safety.name}


@router.get("/healthz")
async def healthz():
    return {
        "status": "ok",
        "version": config.VERSION,
        "engine": engine_mod.engine_manager.name,
        "db": config.DB_PATH.exists(),
        "scheduler": manager.scheduler.running,
    }


@router.get("/system/update-check", dependencies=protected)
async def update_check():
    """对比本地版本号与 GitHub 最新 Release 版本号，判断是否有更新。"""
    current = config.VERSION
    try:
        async with httpx.AsyncClient(
            timeout=8, follow_redirects=True, trust_env=True,
            headers={"User-Agent": config.HTTP_UA, "Accept": "application/json"},
        ) as client:
            resp = await client.get(config.UPDATE_CHECK_URL)
        if resp.status_code >= 400:
            return {"current": current, "latest": None, "has_update": False,
                    "release_url": config.REPO_URL, "error": f"更新源返回 HTTP {resp.status_code}"}
        data = resp.json()
        latest = data.get("tag_name") or None
        release_url = data.get("html_url") or config.REPO_URL
        return {"current": current, "latest": latest,
                "has_update": _is_newer(latest, current),
                "release_url": release_url, "error": None}
    except Exception:
        return {"current": current, "latest": None, "has_update": False,
                "release_url": config.REPO_URL, "error": "无法连接更新源，请检查网络"}

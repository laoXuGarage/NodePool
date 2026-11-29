"""Airport management and manual pull.

This router only drives the fetch chain. It never triggers detection or
publishing; pool changes take effect on the next independent detect/publish cycle.
"""
from fastapi import APIRouter, Depends, HTTPException

from backend import config
from backend.api.deps import protected
from backend.database import db
from backend.fetch import service as fetch_service
from backend.models.schemas import AirportIn, AirportPatch

router = APIRouter(prefix="/airports")


def _airport_payload(row: dict) -> dict:
    filtered = fetch_service.filtered_count(row["id"])
    upload = int(row.get("traffic_upload") or 0)
    download = int(row.get("traffic_download") or 0)
    used = upload + download
    total = int(row.get("traffic_total") or 0)
    percent = min(100, round(used * 100 / total)) if total else 0
    return {
        "id": row["id"], "name": row["name"], "url": row["url"], "enabled": bool(row["enabled"]),
        "interval_minutes": row["interval_minutes"], "daily_time": row["daily_time"],
        "last_attempt_at": row["last_attempt_at"], "last_success_at": row["last_success_at"],
        "last_status": row["last_status"], "last_error": row["last_error"],
        "node_count": row["node_count"] + filtered,
        "pool_count": row["node_count"] if row["enabled"] else 0,
        "filter_keywords": fetch_service.normalize_keywords(row.get("filter_keywords")),
        "filtered_count": filtered,
        "speed_excluded": bool(row.get("speed_excluded")),
        "traffic_available": bool(row.get("traffic_updated_at")),
        "traffic_upload": upload,
        "traffic_download": download,
        "traffic_used": used,
        "traffic_total": total,
        "traffic_percent": percent,
        "traffic_expire": int(row.get("traffic_expire") or 0),
        "traffic_updated_at": row.get("traffic_updated_at"),
        "url_masked": (row["url"][:32] + "...") if len(row["url"]) > 40 else row["url"],
    }


@router.get("", dependencies=protected)
async def list_airports():
    return [_airport_payload(a) for a in fetch_service.all_airports()]


@router.post("", dependencies=protected)
async def create_airport(payload: AirportIn):
    exists = db.row("SELECT id FROM airports WHERE name=?", (payload.name,))
    if exists:
        raise HTTPException(status_code=400, detail="机场名称已被使用")
    stamp = db.now()
    keywords = (fetch_service.normalize_keywords(payload.filter_keywords)
                if payload.filter_keywords is not None else list(config.DEFAULT_FILTER_KEYWORDS))
    airport_id = db.execute(
        """INSERT INTO airports (name, url, enabled, interval_minutes, daily_time, filter_keywords,
           created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)""",
        (payload.name.strip(), payload.url.strip(), int(payload.enabled), payload.interval_minutes,
         payload.daily_time, db.dumps(keywords), stamp, stamp),
    )
    db.append_log("INFO", "机场", f"新增机场：{payload.name}")
    return _airport_payload(fetch_service.airport_by_id(airport_id))


@router.patch("/{airport_id}", dependencies=protected)
async def update_airport(airport_id: int, payload: AirportPatch):
    airport = fetch_service.airport_by_id(airport_id)
    if not airport:
        raise HTTPException(status_code=404, detail="机场不存在")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        if db.row("SELECT id FROM airports WHERE name=? AND id<>?", (data["name"], airport_id)):
            raise HTTPException(status_code=400, detail="机场名称已被使用")
        airport["name"] = data["name"].strip()
    for key in ("url", "daily_time"):
        if key in data and data[key] is not None:
            airport[key] = data[key].strip()
    if "enabled" in data and data["enabled"] is not None:
        airport["enabled"] = int(bool(data["enabled"]))
    if data.get("interval_minutes") is not None:
        airport["interval_minutes"] = int(data["interval_minutes"])
    keywords_changed = "filter_keywords" in data
    keywords = (fetch_service.normalize_keywords(data.get("filter_keywords"))
                if keywords_changed else fetch_service.normalize_keywords(airport.get("filter_keywords")))
    db.execute(
        """UPDATE airports SET name=?, url=?, enabled=?, interval_minutes=?, daily_time=?,
           filter_keywords=?, updated_at=? WHERE id=?""",
        (airport["name"], airport["url"], airport["enabled"], airport["interval_minutes"],
         airport["daily_time"], db.dumps(keywords), db.now(), airport_id),
    )
    if keywords_changed:
        fetch_service.reclassify_airport(airport_id, keywords)
    if "enabled" in data:
        if airport["enabled"]:
            db.execute("UPDATE airports SET last_attempt_at=? WHERE id=?", (db.now(), airport_id))
            db.append_log("INFO", "拉取",
                          f"{airport['name']}：已启用，直接恢复缓存节点，无需重新拉取")
        else:
            db.append_log("INFO", "拉取", f"{airport['name']}：已停用，节点退出缓存池")
    return _airport_payload(fetch_service.airport_by_id(airport_id))


@router.delete("/{airport_id}", dependencies=protected)
async def delete_airport(airport_id: int):
    airport = fetch_service.airport_by_id(airport_id)
    if not airport:
        raise HTTPException(status_code=404, detail="机场不存在")
    affected = db.row("SELECT COUNT(*) AS c FROM nodes WHERE airport_id=?", (airport_id,))["c"]
    affected += db.row("SELECT COUNT(*) AS c FROM airport_filtered_nodes WHERE airport_id=?",
                       (airport_id,))["c"]
    db.execute("DELETE FROM nodes WHERE airport_id=?", (airport_id,))
    db.execute("DELETE FROM airport_filtered_nodes WHERE airport_id=?", (airport_id,))
    db.execute("DELETE FROM fetch_logs WHERE airport_id=?", (airport_id,))
    db.execute("DELETE FROM airports WHERE id=?", (airport_id,))
    db.append_log("WARN", "机场", f"删除机场 {airport['name']}，移除 {affected} 个缓存节点")
    return {"ok": True, "removed_nodes": affected}


@router.get("/{airport_id}/filter", dependencies=protected)
async def airport_filter(airport_id: int):
    airport = fetch_service.airport_by_id(airport_id)
    if not airport:
        raise HTTPException(status_code=404, detail="机场不存在")
    return {
        "airport": _airport_payload(airport),
        "keywords": fetch_service.normalize_keywords(airport.get("filter_keywords")),
        "default_keywords": list(config.DEFAULT_FILTER_KEYWORDS),
        "nodes": fetch_service.filtered_nodes(airport_id),
    }


@router.post("/{airport_id}/filter/admit", dependencies=protected)
async def airport_filter_admit(airport_id: int, body: dict):
    fingerprint = str(body.get("fingerprint") or "").strip()
    if not fingerprint:
        raise HTTPException(status_code=400, detail="缺少节点指纹")
    result = fetch_service.admit_filtered_node(airport_id, fingerprint)
    if not result:
        raise HTTPException(status_code=404, detail="被过滤节点不存在，可能已加入缓存池")
    return result


@router.post("/{airport_id}/fetch", dependencies=protected)
async def fetch_airport_now(airport_id: int):
    result = await fetch_service.fetch_one(airport_id, trigger="manual")
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "拉取失败")
    return result


@router.get("/{airport_id}/logs", dependencies=protected)
async def airport_logs(airport_id: int, limit: int = 30):
    return db.rows("SELECT * FROM fetch_logs WHERE airport_id=? ORDER BY id DESC LIMIT ?",
                   (airport_id, min(limit, 200)))

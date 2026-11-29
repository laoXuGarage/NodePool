"""Subscription readout and manual rebuild.

Publishing only renders the subscription from current DB results. It never
forces a detection cycle and never pulls airports.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.api import auth
from backend.api.deps import protected
from backend.database import db
from backend.models.schemas import SubSettings
from backend.publish import builder

router = APIRouter(prefix="/subscription")


def _sub_link(token: str) -> str:
    return f"/sub/all?token={token}"


@router.get("", dependencies=protected)
async def subscription_info(request: Request):
    token = auth.sub_token()
    keywords = builder.filter_keywords()
    speed_levels = builder.speed_filter_tags()
    eligible, _ = builder.collect_nodes()
    keyword_kept, keyword_dropped = builder.apply_name_filter(eligible)
    kept, speed_dropped = builder.apply_speed_filter(keyword_kept)
    dropped = keyword_dropped + speed_dropped
    loon_kept, loon_skipped = builder.loon_plan(kept)
    filter_hint = {
        "keywords": keywords,
        "speed_levels": speed_levels,
        "eligible": len(eligible),
        "kept": len(kept),
        "dropped": len(dropped),
        "keyword_dropped": len(keyword_dropped),
        "speed_dropped": len(speed_dropped),
        "active": bool(keywords or speed_levels),
        "sample": [d.get("name") for d in dropped[:5]],
        "nodes": [n.get("display_name") for n in kept],
        "filtered": [{"name": d.get("name"), "keyword": d.get("keyword"),
                      "reason": d.get("reason"), "reason_type": d.get("reason_type"),
                      "grade": d.get("grade")} for d in dropped],
        "loon": {"available": len(loon_kept), "excluded": sum(loon_skipped.values()),
                 "reasons": loon_skipped},
    }
    return {
        "filter": filter_hint,
        "settings": {
            "sub_name": db.get("sub_name"),
            "sub_token": token,
            "sub_filter_keywords": db.get("sub_filter_keywords") or "",
            "sub_filter_speed_levels": ",".join(builder.speed_filter_tags()),
            "sub_required_groups": db.get("sub_required_groups") or "",
        },
        "meta": builder.meta(),
        "links": {
            "path": _sub_link(token),
            "loon": _sub_link(token) + "&format=loon",
            "clash": _sub_link(token) + "&format=clash",
            "singbox": _sub_link(token) + "&format=singbox",
            "base64": _sub_link(token) + "&format=base64",
        },
        "base_url": str(request.base_url).rstrip("/"),
        "queryless": {
            "loon": f"/sub/all/{token}/loon",
            "clash": f"/sub/all/{token}/clash",
            "singbox": f"/sub/all/{token}/singbox",
            "base64": f"/sub/all/{token}/base64",
        },
    }


@router.patch("", dependencies=protected)
async def update_subscription(payload: SubSettings):
    if payload.sub_name:
        db.set_setting("sub_name", payload.sub_name.strip())
    if payload.regenerate_token:
        db.set_setting("sub_token", secrets.token_urlsafe(24))
        db.append_log("INFO", "订阅", "订阅令牌已重新生成")
    elif payload.sub_token:
        token = payload.sub_token.strip()
        if token:
            db.set_setting("sub_token", token)
    if "sub_filter_keywords" in payload.model_fields_set:
        db.set_setting("sub_filter_keywords", (payload.sub_filter_keywords or "").strip())
    if "sub_filter_speed_levels" in payload.model_fields_set:
        raw = (payload.sub_filter_speed_levels or "").strip()
        try:
            tags = builder.parse_speed_filter_tags(raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        db.set_setting("sub_filter_speed_levels",
                       ",".join(t for t in builder.SPEED_FILTER_ORDER if t in tags))
    if "sub_required_groups" in payload.model_fields_set:
        raw = (payload.sub_required_groups or "").replace("，", ",")
        submitted = {p.strip() for p in raw.split(",") if p.strip()}
        groups = db.rows("SELECT ident, sort_order FROM test_groups ORDER BY sort_order, id")
        kept = [g["ident"] for g in groups if g["ident"] in submitted]
        db.set_setting("sub_required_groups", ",".join(kept))
    return {"ok": True}


@router.post("/rebuild", dependencies=protected)
async def rebuild_subscription():
    return builder.publish(reason="manual rebuild")

"""Speed scope list mirrors the active subscription: disabled airports drop out."""
import asyncio
from datetime import datetime

import pytest
from fastapi import HTTPException

from backend.api.routers import speed
from backend.database import db

NOW = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _add(name, enabled):
    db.execute(
        "INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,"
        "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (name, "https://x", enabled, 3, 0, "ok", NOW, NOW))
    return db.row("SELECT id FROM airports WHERE name=?", (name,))["id"]


def test_overview_lists_enabled_airports_only():
    _add("启用机场", 1)
    _add("停用机场", 0)
    overview = asyncio.run(speed.speed_overview())
    assert [a["name"] for a in overview["airports"]] == ["启用机场"]


def test_patch_exclusion_rejects_disabled_airport():
    bid = _add("停用机场", 0)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(speed.speed_airport_exclusion(bid, {"speed_excluded": False}))
    assert exc.value.status_code == 400

"""Cycle lifecycle: after a finished cycle the leftover progress snapshot is
cleared, so a refresh does not show a stale partial bar or a phantom idle run.
"""
import asyncio

from backend.database import db
from backend.detect import service as detect_service
from backend.detect.state import state
from backend.testers import engine as engine_mod
from backend.testers.engine import Outcome


class _FakeManager:
    async def prepare(self, nodes):
        return None

    async def test(self, node, group, proxy=None):
        return Outcome(True, 100)


def _seed_pool() -> None:
    db.set_setting("detect_attempts", 1)
    db.set_setting("detect_pass_min", 1)
    db.set_setting("global_concurrency", 1)
    db.set_setting("group_concurrency", 1)
    aid = db.execute(
        "INSERT INTO airports (name, url, enabled, created_at, updated_at) VALUES (?,?,?,?,?)",
        ("a1", "http://x", 1, db.now(), db.now()))
    db.execute(
        "INSERT INTO test_groups (name, ident, url, enabled, sort_order, created_at)"
        " VALUES (?,?,?,?,?,?)",
        ("Google", "GG", "http://g", 1, 0, db.now()))
    db.execute(
        """INSERT INTO nodes (airport_id, raw_name, protocol, server, port, fingerprint,
           params, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (aid, "n1", "vless", "1.2.3.4", 443, "fp1", "{}", db.now(), db.now()))


def test_finished_cycle_clears_progress_snapshot(monkeypatch):
    _seed_pool()
    monkeypatch.setattr(engine_mod, "engine_manager", _FakeManager())

    result = asyncio.run(detect_service.run_cycle(reason="test"))

    assert result["ok"] is True
    # finally reset: no stale partial progress survives a finished cycle.
    assert state.running is False
    assert state.done == 0
    assert state.total == 0
    assert state.group_progress == []
    assert state.current is None
    assert state.started_at is None
    assert state.batch_id is None
    assert state.phase == "空闲"

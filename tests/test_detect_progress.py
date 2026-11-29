"""Live progress mirroring: the running total must advance per completed business,
not only once the whole cycle finishes."""
import asyncio

from backend.database import db
from backend.detect import service as detect_service
from backend.detect.state import state
from backend.testers import engine as engine_mod
from backend.testers.engine import Outcome


class _FakeManager:
    def __init__(self, outcome):
        self.outcome = outcome

    async def test(self, node, group):
        return self.outcome


def test_done_count_is_mirrored_live(monkeypatch):
    db.set_setting("detect_attempts", 1)
    db.set_setting("detect_pass_min", 1)
    monkeypatch.setattr(engine_mod, "engine_manager", _FakeManager(Outcome(True, 100)))

    node = {"id": 1, "airport_id": 1, "raw_name": "n1", "protocol": "vless",
            "server": "1.2.3.4", "port": 443, "params": {}, "fingerprint": "fp1"}
    group = {"id": 1, "name": "Google", "timeout": 5}
    counters = {"done": 0, "ok": 0, "groups": {}}
    outcomes = {}
    state.batch_id = 1
    state.running = True
    state.group_progress = []

    try:
        asyncio.run(detect_service._test_business(
            node, group, asyncio.Semaphore(10), asyncio.Lock(), counters, outcomes))
    finally:
        state.batch_id = None
        state.running = False

    assert counters["done"] == 1
    # The running total must be mirrored immediately, otherwise the dashboard
    # progress bar stays at 0% for the entire cycle.
    assert state.done == 1
    assert (1, 1) in outcomes

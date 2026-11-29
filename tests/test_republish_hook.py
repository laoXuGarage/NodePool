"""Republish hook: only a cleanly completed cycle republishes once.

Stopped/failed cycles keep the previous valid subscription untouched. The hook
is shared by the scheduled job and the manual detect API router.
"""
import asyncio

from backend.scheduler import manager


def test_clean_completion_publishes(monkeypatch):
    calls = []
    monkeypatch.setattr(manager.builder, "publish", lambda **kw: calls.append(kw))
    manager.republish_after_detect({"ok": True, "stopped": False, "batch_id": 9})
    assert calls == [{"reason": "detect-complete", "batch_id": 9}]


def test_stopped_cycle_keeps_old_subscription(monkeypatch):
    calls = []
    monkeypatch.setattr(manager.builder, "publish", lambda **kw: calls.append(kw))
    manager.republish_after_detect({"ok": True, "stopped": True, "batch_id": 9})
    assert calls == []


def test_failed_cycle_keeps_old_subscription(monkeypatch):
    calls = []
    monkeypatch.setattr(manager.builder, "publish", lambda **kw: calls.append(kw))
    manager.republish_after_detect({"ok": False, "batch_id": 9})
    assert calls == []


def test_none_result_no_publish(monkeypatch):
    calls = []
    monkeypatch.setattr(manager.builder, "publish", lambda **kw: calls.append(kw))
    manager.republish_after_detect(None)
    assert calls == []


def test_publish_failure_only_logs(monkeypatch):
    def _boom(**_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(manager.builder, "publish", _boom)
    logs = []
    monkeypatch.setattr(manager.db, "append_log",
                        lambda level, src, msg: logs.append((level, src, msg)))
    # A publish failure must not raise out of the hook.
    manager.republish_after_detect({"ok": True, "stopped": False, "batch_id": 9})
    assert logs and logs[0][0] == "ERROR"


def test_manual_task_passes_result_to_hook(monkeypatch):
    from backend.api.routers import detect

    async def _fake_cycle(reason):
        return {"ok": True, "stopped": False, "batch_id": 3}

    captured = []
    monkeypatch.setattr(detect.detect_service, "run_cycle", _fake_cycle)
    monkeypatch.setattr(manager, "republish_after_detect",
                        lambda result: captured.append(result))

    asyncio.run(detect._run_manual_detect())
    assert captured == [{"ok": True, "stopped": False, "batch_id": 3}]

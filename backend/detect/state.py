"""Detection batch runtime state.

Plain in-memory progress/control state owned by the detect chain. It does not
import fetch, speed or publish; other chains only read coarse occupancy flags
from the neutral runtime_state registry.
"""
import asyncio
from datetime import datetime


class DetectState:
    def __init__(self) -> None:
        self.cycle_lock = asyncio.Lock()
        self.running = False
        self.batch_id: int | None = None
        self.started_at: str | None = None
        self.total = 0
        self.done = 0
        self.phase = "idle"
        self.current_groups: list[str] = []
        self.last_error: str | None = None
        self.last_cycle_at: datetime | None = None
        self.group_progress: list[dict] = []
        self.block_index = 0
        self.blocks = 0
        self.block_size = 0
        self.paused = False
        self.stop_requested = False
        self.pause_event: asyncio.Event | None = None
        self.deferred = False
        self.deferred_reason: str | None = None
        self.defer_lock = asyncio.Lock()
        self.current: dict | None = None
        self.airport_names: dict = {}

    def as_dict(self) -> dict:
        return {
            "running": self.running,
            "batch_id": self.batch_id,
            "started_at": self.started_at,
            "total": self.total,
            "done": self.done,
            "progress": round(self.done / self.total * 100, 1) if self.total else 0,
            "phase": self.phase,
            "groups": self.current_groups,
            "last_error": self.last_error,
            "last_cycle_at": self.last_cycle_at.strftime("%Y-%m-%d %H:%M:%S")
            if self.last_cycle_at else None,
            "group_progress": self.group_progress,
            "block_index": self.block_index,
            "blocks": self.blocks,
            "block_size": self.block_size,
            "paused": self.paused,
            "stop_requested": self.stop_requested,
            "deferred": self.deferred,
            "deferred_reason": self.deferred_reason,
            "current": self.current,
        }

    def request_pause(self) -> dict:
        if not self.running or self.stop_requested:
            return {"ok": False, "error": "当前没有可暂停的检测批次"}
        if self.paused:
            return {"ok": True, "already": True, **self.as_dict()}
        if self.pause_event is None:
            self.pause_event = asyncio.Event()
        self.pause_event.clear()
        self.paused = True
        self.phase = "已暂停"
        return {"ok": True, **self.as_dict()}

    def request_resume(self) -> dict:
        if not self.running or not self.paused:
            return {"ok": False, "error": "当前没有已暂停的检测批次"}
        if self.pause_event is None:
            self.pause_event = asyncio.Event()
        self.pause_event.set()
        self.paused = False
        self.phase = "检测中"
        return {"ok": True, **self.as_dict()}

    def request_stop(self) -> dict:
        if not self.running:
            return {"ok": False, "error": "当前没有正在运行的检测批次"}
        self.stop_requested = True
        self.paused = False
        self.phase = "正在停止"
        if self.pause_event is None:
            self.pause_event = asyncio.Event()
        self.pause_event.set()
        return {"ok": True, **self.as_dict()}


state = DetectState()

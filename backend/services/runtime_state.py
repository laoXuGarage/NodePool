"""Neutral runtime flags shared between independent worker chains.

This module only carries plain process-wide booleans/sets. It deliberately does
NOT import fetch / detect / speed / publish services, so the worker chains can
observe each other's coarse occupancy state for concurrency purposes without
any implicit call or reverse trigger.
"""
import asyncio

# fetch chain: airport ids currently being pulled
_fetching: set[int] = set()
_fetch_lock = asyncio.Lock()

# detect chain: whether a detection batch is currently running
_detect_running = False


async def add_fetching(airport_id: int) -> None:
    async with _fetch_lock:
        _fetching.add(airport_id)


async def remove_fetching(airport_id: int) -> None:
    async with _fetch_lock:
        _fetching.discard(airport_id)


def fetching() -> set[int]:
    return set(_fetching)


def set_detect_running(value: bool) -> None:
    global _detect_running
    _detect_running = value


def detect_running() -> bool:
    return _detect_running

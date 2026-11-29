"""Architecture guard: the four chains stay decoupled.

* fetch  -> only reads URLs, writes the pool; never triggers detect / publish / speed.
* detect -> judges pool nodes; never pulls airports, re-parses or publishes.
* speed  -> download judging over the pool; never pulls, detects or publishes.
* publish-> renders from current DB results; may read the speed view, but never
  imports fetch or detect services.

The scheduler (composition root) is the only place allowed to wire the chains.
"""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"

CHAINS = {
    "fetch": ["detect", "publish", "speed"],
    "detect": ["fetch", "publish", "speed"],
    "speed": ["fetch", "detect", "publish"],
    "publish": ["fetch", "detect"],
}

IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+backend\.([a-z_]+)", re.M)


def _sources(chain: str) -> list[Path]:
    return list((BACKEND / chain).rglob("*.py"))


def test_no_forbidden_cross_chain_imports():
    for chain, forbidden in CHAINS.items():
        for path in _sources(chain):
            text = path.read_text(encoding="utf-8")
            imported = set(IMPORT_RE.findall(text))
            leaked = imported & set(forbidden)
            assert not leaked, f"{path.name} in {chain} imports forbidden chain: {leaked}"


def test_detect_source_never_triggers_pull_or_publish():
    for path in _sources("detect"):
        text = path.read_text(encoding="utf-8")
        assert "fetch_airport" not in text
        assert "fetch_one" not in text
        assert "builder.publish" not in text
        assert "publish(" not in text


def test_fetch_source_never_triggers_detect_or_publish():
    for path in _sources("fetch"):
        text = path.read_text(encoding="utf-8")
        assert "run_cycle" not in text
        assert "test_single_node" not in text
        assert "builder.publish" not in text


def test_speed_source_never_triggers_fetch_detect_or_publish():
    for path in _sources("speed"):
        text = path.read_text(encoding="utf-8")
        assert "fetch_airport" not in text
        assert "run_cycle" not in text
        assert "builder.publish" not in text


def test_detect_republish_does_not_pull_airports():
    """After a completed detect cycle the scheduler may republish once, but
    that detect/republish path must never pull airports."""
    manager = (BACKEND / "scheduler" / "manager.py").read_text(encoding="utf-8")
    detect_job = manager.split("async def job_detect")[1].split("# ----")[0]
    assert "fetch_airport" not in detect_job

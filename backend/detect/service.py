"""Detection chain: judge business access for nodes already in the pool.

Responsibility boundary (decoupled):
- Reads only the current node pool from the database.
- Runs each business independently; one business never affects another.
- Writes only detection results and derived business labels.
- NEVER imports fetch / publish / speed chains, and never triggers a pull,
  refresh, re-parse, pool rebuild or subscription publish.

Detection rule per business (node x business):
- Run ``detect_attempts`` independent attempts in one round.
- Pass only when at least ``detect_pass_min`` attempts succeed.
- Record the MIN response latency among successful requests.
- Failures, timeouts and invalid responses do not count as success.

Results are held in memory for the whole cycle and committed in one unified
write; a stopped/failed cycle does not overwrite the previous valid results
or subscription.
"""
import asyncio
import ipaddress
import random
from datetime import datetime, timedelta

from backend import config
from backend.database import db
from backend.services import runtime_gate, runtime_state
from backend.services.runtime_gate import gate
from backend.testers import engine as engine_mod
from backend.detect.state import state

BLOCK_SIZE = 200


class CycleStopped(Exception):
    """User stopped the current batch; it is not a failure."""


# ---------------------------------------------------------------------------- dispersion
def dispersion_key(node: dict, mask: int) -> str:
    server = node["server"]
    try:
        ip = ipaddress.ip_address(server)
        return str(ipaddress.ip_network(f"{ip}/{mask}", strict=False))
    except ValueError:
        return f"domain:{server.lower()}"


def disperse(nodes: list[dict], mask: int) -> list[dict]:
    items = list(nodes)
    random.shuffle(items)
    buckets: dict[str, list[dict]] = {}
    for node in items:
        buckets.setdefault(dispersion_key(node, mask), []).append(node)
    keys = list(buckets)
    random.shuffle(keys)
    out: list[dict] = []
    while len(out) < len(items):
        for key in keys:
            if buckets[key]:
                out.append(buckets[key].pop())
    return out


# ---------------------------------------------------------------------------- helpers
def due_groups(ids: list[int] | None = None) -> list[dict]:
    groups = db.rows("SELECT * FROM test_groups WHERE enabled=1 ORDER BY sort_order, id")
    if ids:
        groups = [g for g in groups if g["id"] in ids]
    timeout = db.get_int("test_timeout", 8)
    for group in groups:
        group["timeout"] = timeout
    return groups


async def _wait_control_point() -> None:
    if state.pause_event is not None and not state.pause_event.is_set():
        state.paused = True
        if state.phase != "正在停止":
            state.phase = "已暂停"
        await state.pause_event.wait()
        state.paused = False
        if state.running and not state.stop_requested and state.phase == "已暂停":
            state.phase = "检测中"
    if state.stop_requested:
        raise CycleStopped


def _evaluate(outcomes: list) -> dict:
    """Aggregate attempts: pass when successes reach the minimum; MIN success latency."""
    attempts = len(outcomes)
    successes = [o for o in outcomes if o.ok and o.latency_ms is not None]
    success_count = len(successes)
    pass_min = max(1, db.get_int("detect_pass_min", 2))
    ok = success_count >= pass_min
    latency = min((o.latency_ms for o in successes), default=None)
    error_type = next((o.error_type for o in outcomes if not o.ok), None)
    message = next((o.message for o in outcomes if not o.ok), None)
    return {"ok": ok, "latency_ms": latency, "attempts": attempts,
            "success_count": success_count, "error_type": error_type, "message": message}


# ---------------------------------------------------------------------------- per-node business test
async def _test_business(node: dict, group: dict, global_sem, node_lock, counters: dict,
                        outcomes: dict) -> None:
    mask = db.get_int("dispersion_mask", 24)
    if mask not in (8, 16, 24, 32):
        mask = 24
    async with node_lock:
        async with global_sem:
            await _wait_control_point()
            attempts = max(1, db.get_int("detect_attempts", 3))
            results: list = []
            for _ in range(attempts):
                await _wait_control_point()
                await asyncio.sleep(engine_mod.jitter_ms())
                outcome = await engine_mod.engine_manager.test(node, group)
                results.append(outcome)
            agg = _evaluate(results)
            outcomes[(node["id"], group["id"])] = agg
            counters["done"] += 1
            counters["ok"] += 1 if agg["ok"] else 0
            counters["groups"][group["name"]] = counters["groups"].get(group["name"], 0) + 1
            # Mirror the running total live so the progress bar advances during the
            # cycle; previously this was only assigned once after the whole gather.
            state.done = counters["done"]
            if state.batch_id is not None and counters["done"] % 10 == 0:
                db.execute("UPDATE batches SET processed_count=? WHERE id=?",
                           (counters["done"], state.batch_id))
            for item in state.group_progress:
                if item["name"] == group["name"]:
                    item["done"] = counters["groups"][group["name"]]
            state.current = {
                "airport": state.airport_names.get(node.get("airport_id")),
                "node": node["raw_name"], "stage": f"业务 {group['name']}",
                "result": "通过" if agg["ok"] else "未通过",
                "latency": agg["latency_ms"], "protocol": node.get("protocol"),
            }


async def _group_task(group: dict, nodes: list[dict], global_sem, node_locks: dict,
                      counters: dict, outcomes: dict) -> None:
    group_sem = asyncio.Semaphore(max(1, db.get_int("group_concurrency", 5)))

    async def one(node: dict) -> None:
        try:
            if state.stop_requested:
                return
            await _wait_control_point()
            async with group_sem:
                await _test_business(node, group, global_sem, node_locks[node["id"]],
                                     counters, outcomes)
        except CycleStopped:
            raise
        except Exception as exc:
            db.append_log("ERROR", "检测", f"{group['name']} / {node['raw_name']}：检测异常：{exc}")

    await asyncio.gather(*(one(node) for node in nodes))
    db.execute("UPDATE test_groups SET last_run_at=? WHERE id=?", (db.now(), group["id"]))
    db.append_log("INFO", "检测", f"业务 {group['name']} 完成本批（{len(nodes)} 个节点）")


# ---------------------------------------------------------------------------- unified commit
def _commit_outcomes(batch_id: int, outcomes: dict) -> None:
    """One transaction: persist the full cycle's results and refresh labels.

    Labels are derived from the newest completed result per node x business.
    A cycle that did not complete must not reach here with partial state.
    """
    if not outcomes:
        return
    with db.transaction() as conn:
        for (node_id, group_id), agg in outcomes.items():
            conn.execute(
                """INSERT INTO results
                   (node_id, group_id, batch_id, ok, latency_ms, attempts, success_count,
                    error_type, message, ts) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (node_id, group_id, batch_id, 1 if agg["ok"] else 0, agg["latency_ms"],
                 agg["attempts"], agg["success_count"], agg["error_type"],
                 (agg["message"] or "")[:300], db.now()),
            )
        # Refresh node last-tested timestamp for every touched node
        touched = {node_id for (node_id, _) in outcomes}
        for node_id in touched:
            conn.execute("UPDATE nodes SET last_tested_at=?, updated_at=? WHERE id=?",
                         (db.now(), db.now(), node_id))


# ---------------------------------------------------------------------------- cycle
async def run_cycle(group_ids: list[int] | None = None, reason: str = "schedule") -> dict:
    """Run a detection cycle over the current pool. Does not fetch or publish."""
    if state.running:
        return {"ok": False, "error": "已有检测正在运行", "batch_id": state.batch_id}
    if not await gate.try_acquire("detect", "节点检测"):
        async with state.defer_lock:
            if state.deferred:
                return {"ok": False, "deferred": True,
                        "error": "节点检测已在等待下载测速完成"}
            state.deferred = True
            state.deferred_reason = f"{gate.label}进行中，检测已延迟"
            state.phase = "等待下载测速完成"
        try:
            await gate.acquire_wait("detect", "节点检测")
        finally:
            state.deferred = False
            state.deferred_reason = None
    try:
        return await _run_cycle(group_ids=group_ids, reason=reason)
    finally:
        await gate.release("detect")


async def _run_cycle(group_ids: list[int] | None = None, reason: str = "schedule") -> dict:
    if state.running:
        return {"ok": False, "error": "已有检测正在运行", "batch_id": state.batch_id}
    groups = due_groups(ids=group_ids)
    if not groups:
        return {"ok": False, "error": "没有启用的业务标签"}
    cycle_label = "定时检测" if reason == "schedule" else "手动检测"
    # Candidates are read from the current pool only; no pull/refresh happens here.
    nodes = db.rows(
        """SELECT n.id, n.airport_id, n.raw_name, n.protocol, n.server, n.port, n.params,
                  n.fingerprint
           FROM nodes n JOIN airports a ON a.id=n.airport_id
           WHERE a.enabled=1 ORDER BY n.id"""
    )
    if not nodes:
        return {"ok": False, "error": "缓存池为空，请先添加机场并拉取订阅"}

    outcomes: dict = {}
    async with state.cycle_lock, engine_mod.operation_lock:
        state.running = True
        runtime_state.set_detect_running(True)
        state.paused = False
        state.stop_requested = False
        state.pause_event = asyncio.Event()
        state.pause_event.set()
        state.phase = "检测中"
        state.started_at = db.now()
        state.last_error = None
        state.total = len(nodes) * len(groups)
        state.done = 0
        state.current_groups = [g["name"] for g in groups]
        state.last_cycle_at = datetime.now()
        batch_id = db.execute(
            "INSERT INTO batches (started_at, status, target_count, groups, note) VALUES (?,?,?,?,?)",
            (state.started_at, "running", state.total,
             db.dumps([{"id": g["id"], "name": g["name"], "ident": g["ident"]} for g in groups]),
             reason),
        )
        state.batch_id = batch_id
        db.append_log("INFO", "检测",
                      f"{cycle_label}开始：{len(nodes)} 个节点 × {len(groups)} 个业务")
        counters = {"done": 0, "ok": 0, "groups": {}}
        state.group_progress = [
            {"name": g["name"], "ident": g["ident"], "done": 0, "total": len(nodes)}
            for g in groups
        ]
        state.blocks = (len(nodes) + BLOCK_SIZE - 1) // BLOCK_SIZE
        state.current = None
        state.airport_names = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM airports")}
        state.block_index = 0
        state.block_size = 0
        global_sem = asyncio.Semaphore(max(1, db.get_int("global_concurrency", 10)))
        node_locks = {n["id"]: asyncio.Lock() for n in nodes}
        mask = db.get_int("dispersion_mask", 24)
        completed_cleanly = True
        try:
            for offset in range(0, len(nodes), BLOCK_SIZE):
                await _wait_control_point()
                block = nodes[offset:offset + BLOCK_SIZE]
                block = disperse(block, mask)
                state.block_index = offset // BLOCK_SIZE + 1
                state.block_size = len(block)
                state.phase = f"绑定第 {state.block_index}/{state.blocks} 块"
                await engine_mod.engine_manager.prepare(block)
                state.phase = "检测中"
                tasks = [
                    _group_task(g, block, global_sem, node_locks, counters, outcomes)
                    for g in groups
                ]
                await asyncio.gather(*tasks)
            stopped = state.stop_requested
            state.done = counters["done"]
            if stopped:
                # Partial cycle: do not commit partial results over the prior valid state.
                completed_cleanly = False
                db.execute(
                    "UPDATE batches SET finished_at=?, status='stopped', processed_count=? WHERE id=?",
                    (db.now(), counters["done"], batch_id),
                )
                db.append_log("INFO", "检测",
                              f"检测已停止：已处理 {counters['done']}/{state.total}，"
                              "保留上一份有效结果")
            else:
                # Unified write: only now are results/labels persisted.
                _commit_outcomes(batch_id, outcomes)
                db.execute(
                    "UPDATE batches SET finished_at=?, status='complete', processed_count=? WHERE id=?",
                    (db.now(), counters["done"], batch_id),
                )
                db.append_log("INFO", "检测",
                              f"{cycle_label}完成：已处理 {counters['done']}/{state.total}")
            return {"ok": True, "batch_id": batch_id, "processed": counters["done"],
                    "total": state.total, "stopped": stopped, "reason": reason}
        except asyncio.CancelledError:
            completed_cleanly = False
            db.append_log("WARN", "检测", "检测任务被取消，保留上一份有效结果")
            raise
        except CycleStopped:
            completed_cleanly = False
            db.execute(
                "UPDATE batches SET finished_at=?, status='stopped', processed_count=? WHERE id=?",
                (db.now(), counters["done"], batch_id),
            )
            return {"ok": False, "batch_id": batch_id, "error": "检测已停止",
                    "processed": counters["done"], "total": state.total}
        except Exception as exc:
            completed_cleanly = False
            state.last_error = "检测失败，请查看系统日志"
            db.execute(
                "UPDATE batches SET finished_at=?, status='failed', note=? WHERE id=?",
                (db.now(), state.last_error[:500], batch_id),
            )
            db.append_log("ERROR", "检测", f"检测失败：{state.last_error}（{exc}）")
            return {"ok": False, "batch_id": batch_id, "error": state.last_error}
        finally:
            state.running = False
            runtime_state.set_detect_running(False)
            state.paused = False
            state.stop_requested = False
            if state.pause_event is not None:
                state.pause_event.set()
            state.phase = "空闲"
            state.batch_id = None
            state.current_groups = []
            # Clear the leftover progress snapshot so a finished/aborted cycle
            # does not keep showing a stale partial bar on refresh.
            state.done = 0
            state.total = 0
            state.group_progress = []
            state.current = None
            state.started_at = None
            state.block_index = 0
            state.blocks = 0
            state.block_size = 0
            # A failed/stopped cycle never publishes; publishing is the publish chain's job.


async def test_single_node(node_id: int, group_ids: list[int] | None = None) -> dict:
    """On-demand detection for one node, reusing the same engine and gate."""
    if state.running:
        return {"ok": False, "error": "已有检测在运行，请完成后重试"}
    if not await gate.try_acquire("detect", "节点检测"):
        return {"ok": False, "deferred": True, "error": f"{gate.label}进行中，节点检测已延迟"}
    try:
        return await _test_single_node(node_id, group_ids)
    finally:
        await gate.release("detect")


async def _test_single_node(node_id: int, group_ids: list[int] | None) -> dict:
    node = db.row(
        """SELECT n.*, a.enabled AS airport_enabled FROM nodes n
           JOIN airports a ON a.id=n.airport_id WHERE n.id=?""", (node_id,))
    if not node:
        return {"ok": False, "error": "节点不存在"}
    if not node["airport_enabled"]:
        return {"ok": False, "error": "节点所属机场已停用：请先启用该机场后再检测"}
    groups = due_groups(ids=group_ids)
    if not groups:
        return {"ok": False, "error": "没有启用的业务标签"}
    async with engine_mod.operation_lock:
        await engine_mod.engine_manager.prepare([node])
        results = []
        for group in groups:
            outcomes = []
            attempts = max(1, db.get_int("detect_attempts", 3))
            for _ in range(attempts):
                outcome = await engine_mod.engine_manager.test(node, group)
                outcomes.append(outcome)
                await asyncio.sleep(engine_mod.jitter_ms())
            agg = _evaluate(outcomes)
            results.append({"group": group["name"], "ident": group["ident"], "ok": agg["ok"],
                             "latency_ms": agg["latency_ms"], "attempts": agg["attempts"],
                             "success_count": agg["success_count"], "error_type": agg["error_type"],
                             "message": agg["message"]})
        # Single-node on-demand result is persisted as the newest completed result.
        with db.transaction() as conn:
            for group, agg in zip(groups, results):
                conn.execute(
                    """INSERT INTO results
                       (node_id, group_id, batch_id, ok, latency_ms, attempts, success_count,
                        error_type, message, ts) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (node_id, group["id"], None, 1 if agg["ok"] else 0, agg["latency_ms"],
                     agg["attempts"], agg["success_count"], agg["error_type"],
                     (agg["message"] or "")[:300], db.now()),
                )
            conn.execute("UPDATE nodes SET last_tested_at=?, updated_at=? WHERE id=?",
                         (db.now(), db.now(), node_id))
        return {"ok": True, "node_id": node_id, "results": results}

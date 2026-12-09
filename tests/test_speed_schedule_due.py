"""Scheduled speed run only enqueues nodes without a fresh valid result."""
from datetime import datetime, timedelta

from backend.database import db
from backend.speed import speedtest

NOW = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _airport(name, excluded=0):
    db.execute(
        "INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (name, "https://x", 1, 1, excluded, "ok", NOW, NOW))
    return db.row("SELECT id FROM airports WHERE name=?", (name,))["id"]


def _node(aid, idx):
    db.execute(
        "INSERT INTO nodes(airport_id,raw_name,protocol,server,port,fingerprint,params,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (aid, f"n{aid}-{idx}", "ss", "1.2.3.4", 443, f"fp{aid}{idx}", "{}", NOW, NOW))
    return db.row("SELECT id FROM nodes WHERE fingerprint=?", (f"fp{aid}{idx}",))["id"]


def _run(nid, status, mb=None, finished=None):
    db.execute(
        "INSERT INTO speed_runs(node_id,started_at,finished_at,status,confidence,mb_per_s,sources_total,sources_ok)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (nid, finished or NOW, finished, status, "normal", mb, 2, 2 if status == "ok" else 0))


def test_schedule_due_only_missing_or_expired():
    db.set_setting("speed_result_ttl_days", "3")
    aid = _airport("待测机场")
    pending = _node(aid, 1)    # 从未测速
    fresh = _node(aid, 2)      # 有效期内有效结果
    stale = _node(aid, 3)      # 结果已过有效期
    failed = _node(aid, 4)     # 只有失败记录，无有效结果
    excluded = _node(_airport("排除机场", 1), 5)

    _run(fresh, "ok", mb=10)
    old = (datetime.now().astimezone() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    _run(stale, "ok", mb=10, finished=old)
    _run(failed, "failed", mb=None)

    due = set(speedtest.eligible_node_ids(new_only=True))
    all_ids = set(speedtest.eligible_node_ids(new_only=False))

    # 定时轮只补测：无结果 / 已过期 / 仅失败；有效期内跳过。
    assert due == {pending, stale, failed}
    # 手动全量重测仍覆盖所有启用且未排除的节点。
    assert all_ids == {pending, fresh, stale, failed}
    assert excluded not in due and excluded not in all_ids

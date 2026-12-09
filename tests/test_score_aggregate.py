"""Score aggregate: ranking, score switches, day equal-weight, snapshots, migration."""
import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from backend import score_aggregate
from backend.api.routers import groups
from backend.database import db
from backend.models.schemas import GroupIn, GroupPatch

NOW = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
# Evening-peak bucket (17:00-24:00) so results and speed runs land in "peak".
PEAK = datetime.now().astimezone().strftime("%Y-%m-%d 20:00:00")


def _seed() -> None:
    db.execute("INSERT INTO test_groups(name,ident,url,enabled,score_enabled,max_latency,created_at)"
               " VALUES(?,?,?,?,?,0,?)", ("业务一", "g1", "https://example.com", 1, 1, NOW))
    gid = db.row("SELECT id FROM test_groups WHERE ident='g1'", ())["id"]

    # One fully completed batch; only its results count as history.
    db.execute(
        """INSERT INTO batches(started_at, finished_at, status, target_count,
               processed_count, groups, published) VALUES(?,?,?,?,?,?,1)""",
        (NOW, PEAK, "complete", 18, 18, '["g1"]'))
    bid = db.row("SELECT id FROM batches ORDER BY id DESC", ())["id"]

    def airport(name, excluded, n):
        db.execute("INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,created_at,updated_at)"
                   " VALUES(?,?,?,?,?,?,?,?)", (name, "https://x", 1, n, excluded, "ok", NOW, NOW))
        return db.row("SELECT id FROM airports WHERE name=?", (name,))["id"]

    def node(aid, idx):
        db.execute("INSERT INTO nodes(airport_id,raw_name,protocol,server,port,fingerprint,params,created_at,updated_at)"
                   " VALUES(?,?,?,?,?,?,?,?,?)",
                   (aid, f"n{aid}-{idx}", "ss", "1.2.3.4", 443, f"fp{aid}{idx}", "{}", NOW, NOW))
        return db.row("SELECT id FROM nodes WHERE fingerprint=?", (f"fp{aid}{idx}",))["id"]

    def result(nid, ok, group_id=None, ts=None):
        db.execute("INSERT INTO results(node_id,group_id,batch_id,ok,latency_ms,attempts,success_count,ts)"
                   " VALUES(?,?,?,?,?,?,?,?)",
                   (nid, group_id or gid, bid, ok, 120 if ok else None, 1, 1 if ok else 0, ts or PEAK))

    # A: 10 nodes, 8 pass at 120ms (band 50), 2 fail; one excellent speed run.
    A = airport("机场A", 0, 10)
    An = [node(A, i) for i in range(1, 11)]
    for i, nid in enumerate(An):
        result(nid, 1 if i < 8 else 0)
    db.execute("INSERT INTO speed_runs(node_id,started_at,finished_at,status,confidence,"
               "grade,mb_per_s,sources_total,sources_ok)"
               " VALUES(?,?,?,?,?,?,?,?,?)",
               (An[0], PEAK, PEAK, "ok", "normal", "excellent", 50, 2, 2))

    # B: 8 nodes, 6 pass, 2 fail; speed excluded -> no download dimension.
    B = airport("机场B", 1, 8)
    Bn = [node(B, i) for i in range(1, 9)]
    for i, nid in enumerate(Bn):
        result(nid, 1 if i < 6 else 0)
    return {"A": A, "B": B, "An": An, "Bn": Bn, "gid": gid, "bid": bid}


def test_compute_ranked_high_to_low():
    _seed()
    entries = score_aggregate.compute_airport_scores()
    assert len(entries) == 2
    assert entries[0]["name"] == "机场A"
    assert entries[1]["name"] == "机场B"
    # A: perf 40, download 100, stability 80*0.6=48 -> 47.6
    assert entries[0]["score"]["dimensions"]["performance"] == 40.0
    assert entries[0]["score"]["dimensions"]["download"] == 100.0
    assert entries[0]["score"]["dimensions"]["stability"] == 48.0
    assert entries[0]["score"]["total"] == 47.6
    # B: excluded from speed -> download drops out, weights renormalize.
    assert entries[1]["score"]["dimensions"]["download"] is None
    assert entries[0]["score"]["total"] > entries[1]["score"]["total"]


def test_score_disabled_tag_never_feeds_score():
    ctx = _seed()
    db.execute("INSERT INTO test_groups(name,ident,url,enabled,score_enabled,max_latency,created_at)"
               " VALUES(?,?,?,?,?,0,?)", ("专项", "g2", "https://gpt.example", 1, 0, NOW))
    g2 = db.row("SELECT id FROM test_groups WHERE ident='g2'", ())["id"]
    # Every A node fails the detection-only tag: must not move any dimension.
    for nid in ctx["An"]:
        db.execute("INSERT INTO results(node_id,group_id,batch_id,ok,latency_ms,attempts,success_count,ts)"
                   " VALUES(?,?,?,?,?,?,?,?)", (nid, g2, ctx["bid"], 0, None, 1, 0, PEAK))
    entry = next(e for e in score_aggregate.compute_airport_scores() if e["name"] == "机场A")
    assert entry["score"]["dimensions"]["performance"] == 40.0
    assert entry["score"]["dimensions"]["stability"] == 48.0


def test_busy_day_does_not_dominate_stability():
    _seed()
    db.execute("INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,created_at,updated_at)"
               " VALUES(?,?,?,?,?,?,?,?)", ("机场D", "https://x", 1, 1, 0, "ok", NOW, NOW))
    did = db.row("SELECT id FROM airports WHERE name='机场D'", ())["id"]
    db.execute("INSERT INTO nodes(airport_id,raw_name,protocol,server,port,fingerprint,params,created_at,updated_at)"
               " VALUES(?,?,?,?,?,?,?,?,?)",
               (did, "d1", "ss", "1.2.3.4", 443, "fpD1", "{}", NOW, NOW))
    nid = db.row("SELECT id FROM nodes WHERE fingerprint='fpD1'", ())["id"]
    gid = db.row("SELECT id FROM test_groups WHERE ident='g1'", ())["id"]
    bid = db.row("SELECT id FROM batches ORDER BY id DESC", ())["id"]
    day1 = (datetime.now().astimezone() - timedelta(days=1)).strftime("%Y-%m-%d 20:00:00")
    day2 = (datetime.now().astimezone() - timedelta(days=2)).strftime("%Y-%m-%d 20:00:00")
    db.execute("INSERT INTO results(node_id,group_id,batch_id,ok,latency_ms,attempts,success_count,ts)"
               " VALUES(?,?,?,?,?,?,?,?)", (nid, gid, bid, 0, None, 1, 0, day1))
    for _ in range(10):
        db.execute("INSERT INTO results(node_id,group_id,batch_id,ok,latency_ms,attempts,success_count,ts)"
                   " VALUES(?,?,?,?,?,?,?,?)", (nid, gid, bid, 1, 120, 1, 1, day2))
    entry = next(e for e in score_aggregate.compute_airport_scores() if e["name"] == "机场D")
    # daily rates 1 and 0 -> node rate .5 -> bucket 50 -> peak weight .6 = 30
    assert entry["score"]["dimensions"]["stability"] == 30.0


def test_switch_combo_blocked_and_allowed():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(groups.create_group(GroupIn(
            name="离线", ident="XX", url="https://x.example/204",
            enabled=False, score_enabled=True)))
    assert exc.value.status_code == 400
    assert "评分" in exc.value.detail

    created = asyncio.run(groups.create_group(GroupIn(
        name="在线", ident="XY", url="https://y.example/204",
        enabled=True, score_enabled=True)))
    with pytest.raises(HTTPException):
        asyncio.run(groups.update_group(created["id"], GroupPatch(enabled=False)))
    patched = asyncio.run(groups.update_group(
        created["id"], GroupPatch(enabled=False, score_enabled=False)))
    assert patched["enabled"] is False and patched["score_enabled"] is False
    with pytest.raises(HTTPException):
        asyncio.run(groups.update_group(created["id"], GroupPatch(score_enabled=True)))


def test_disabled_airport_hidden_but_history_kept():
    _seed()
    db.execute(
        "INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?)", ("机场C", "https://x", 0, 3, 0, "ok", NOW, NOW))
    cid = db.row("SELECT id FROM airports WHERE name='机场C'", ())["id"]

    entries = score_aggregate.compute_airport_scores()
    names = [e["name"] for e in entries]
    assert "机场C" not in names
    assert {"机场A", "机场B"} <= set(names)

    score_aggregate.record_score_snapshot(batch_id=1)
    db.execute(
        """INSERT OR REPLACE INTO score_history
           (ts, batch_id, airport_id, total, performance, download, stability, complete)
           VALUES(?,?,?,?,?,?,?,?)""",
        (NOW, 1, cid, 50, 50, None, 50, 1))
    trend = score_aggregate.score_trend(days=7)
    assert {a["name"] for a in trend["airports"]} == {"机场A", "机场B"}
    assert db.row("SELECT id FROM score_history WHERE airport_id=?", (cid,)) is not None


def test_snapshot_persisted_and_trend_readable():
    _seed()
    score_aggregate.record_score_snapshot(batch_id=1)
    trend = score_aggregate.score_trend(days=7)
    assert {a["name"] for a in trend["airports"]} == {"机场A", "机场B"}
    assert len(trend["points"]) == 1
    scores = trend["points"][0]["scores"]
    assert len(scores) == 2
    assert all(v is not None for v in scores.values())


def test_score_history_migration_preserves_totals():
    conn = db.connect()
    conn.executescript("""
        DROP TABLE IF EXISTS score_history;
        CREATE TABLE score_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL, batch_id INTEGER, airport_id INTEGER NOT NULL,
            total REAL, availability REAL, qualified REAL,
            download REAL, stability REAL,
            complete INTEGER NOT NULL DEFAULT 1, UNIQUE (ts, airport_id));
    """)
    db.execute("INSERT INTO score_history(ts,batch_id,airport_id,total,availability,qualified,download,stability,complete)"
               " VALUES(?,?,?,?,?,?,?,?,1)", (NOW, 1, 999, 66.5, 60, 70, 50, 65))
    db._migrate_score_schema(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(score_history)")}
    assert "performance" in cols and "availability" not in cols
    row = db.row("SELECT total, download, stability FROM score_history WHERE airport_id=999")
    assert row["total"] == 66.5 and row["download"] == 50 and row["stability"] == 65
    db.init_db()  # idempotent after migration

def test_stability_detail_buckets_breakdown():
    _seed()
    entries = score_aggregate.compute_airport_scores()
    a = next(e for e in entries if e["name"] == "机场A")
    s = a["score"]["stability_detail"]
    # 种子数据全部落在晚高峰：peak 有明细，day/night 缺失（不虚构数据）。
    assert set(s["buckets"]) == {"peak"}
    peak = s["buckets"]["peak"]
    assert peak["records"] == s["records"] == 10
    assert peak["fails"] == s["fails"] == 2
    assert peak["anomaly"] == s["anomaly"] == 20.0

"""Score aggregate: ranking, snapshot persistence and trend series."""
from datetime import datetime

from backend import score_aggregate
from backend.database import db

NOW = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
# Evening-peak bucket (17:00-24:00) so valid speed runs count toward download.
PEAK = datetime.now().astimezone().strftime("%Y-%m-%d 20:00:00")


def _seed() -> None:
    db.execute("INSERT INTO test_groups(name,ident,url,enabled,max_latency,created_at)"
               " VALUES(?,?,?,?,0,?)", ("业务一", "g1", "https://example.com", 1, NOW))
    gid = db.row("SELECT id FROM test_groups WHERE ident='g1'", ())["id"]

    # One fully completed batch; only its results/snapshots count as history.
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

    def result(nid, ok):
        db.execute("INSERT INTO results(node_id,group_id,batch_id,ok,latency_ms,attempts,success_count,ts)"
                   " VALUES(?,?,?,?,?,?,?,?)",
                   (nid, gid, bid, ok, 120 if ok else None, 1, 1 if ok else 0, PEAK))

    def snapshot(aid, pool, published):
        db.execute(
            """INSERT OR REPLACE INTO share_history
               (ts, batch_id, reason, airport_id, pool_count, published_count,
                available_count, total_nodes, total_published, total_available, available_known)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (PEAK, bid, "detect-complete", aid, pool, published, published,
             pool, published, published, 1))

    # A: 10 nodes, 8 pass, 8 published, valid excellent evening speed -> high score
    A = airport("机场A", 0, 10)
    An = [node(A, i) for i in range(1, 11)]
    for i, nid in enumerate(An):
        result(nid, 1 if i < 8 else 0)
    snapshot(A, 10, 8)
    db.execute("INSERT INTO speed_runs(node_id,started_at,finished_at,status,confidence,"
               "grade,mb_per_s,sources_total,sources_ok)"
               " VALUES(?,?,?,?,?,?,?,?,?)",
               (An[0], PEAK, PEAK, "ok", "normal", "excellent", 50, 2, 2))

    # B: 8 nodes, 6 pass, 6 published, speed excluded -> lower score
    B = airport("机场B", 1, 8)
    Bn = [node(B, i) for i in range(1, 9)]
    for i, nid in enumerate(Bn):
        result(nid, 1 if i < 6 else 0)
    snapshot(B, 8, 6)


def test_compute_ranked_high_to_low():
    _seed()
    entries = score_aggregate.compute_airport_scores()
    assert len(entries) == 2
    assert entries[0]["name"] == "机场A"
    assert entries[1]["name"] == "机场B"
    assert entries[0]["score"]["total"] > entries[1]["score"]["total"]
    # A carries valid business/qualified/download; B has no download dimension.
    assert entries[0]["score"]["dimensions"]["download"] is not None
    assert entries[1]["score"]["dimensions"]["download"] is None


def test_disabled_airport_hidden_but_history_kept():
    _seed()
    # C 已停用（enabled=0）；B 仅测速排除（speed_excluded=1）但仍启用。
    db.execute(
        "INSERT INTO airports(name,url,enabled,node_count,speed_excluded,last_status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?)", ("机场C", "https://x", 0, 3, 0, "ok", NOW, NOW))
    cid = db.row("SELECT id FROM airports WHERE name='机场C'", ())["id"]

    entries = score_aggregate.compute_airport_scores()
    names = [e["name"] for e in entries]
    assert "机场C" not in names
    # 启用但测速排除的 B 不应被误伤，仍出现在评分表。
    assert {"机场A", "机场B"} <= set(names)

    score_aggregate.record_score_snapshot(batch_id=1)
    # 模拟停用前已落库的历史快照：行保留在库，但走势不渲染停用机场。
    db.execute(
        """INSERT OR REPLACE INTO score_history
           (ts, batch_id, airport_id, total, availability, qualified,
            download, stability, complete) VALUES(?,?,?,?,?,?,?,?,?)""",
        (NOW, 1, cid, 50, 50, 50, None, 50, 1))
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

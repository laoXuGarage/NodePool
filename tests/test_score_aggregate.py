"""Score aggregate: ranking, snapshot persistence and trend series."""
from datetime import datetime

from backend import score_aggregate
from backend.database import db

NOW = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _seed() -> None:
    db.execute("INSERT INTO test_groups(name,ident,url,enabled,max_latency,created_at)"
               " VALUES(?,?,?,?,0,?)", ("业务一", "g1", "https://example.com", 1, NOW))
    gid = db.row("SELECT id FROM test_groups WHERE ident='g1'", ())["id"]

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
        db.execute("INSERT INTO results(node_id,group_id,ok,latency_ms,attempts,success_count,ts)"
                   " VALUES(?,?,?,?,?,?,?)", (nid, gid, ok, 120 if ok else None, 1, 1 if ok else 0, NOW))

    # A: 10 nodes, 8 pass, valid excellent speed -> high score
    A = airport("机场A", 0, 10)
    An = [node(A, i) for i in range(1, 11)]
    for i, nid in enumerate(An):
        result(nid, 1 if i < 8 else 0)
    db.execute("INSERT INTO speed_runs(node_id,started_at,finished_at,status,grade,mb_per_s,sources_total,sources_ok)"
               " VALUES(?,?,?,?,?,?,?,?)", (An[0], NOW, NOW, "ok", "excellent", 50, 2, 2))

    # B: 8 nodes, 6 pass, speed excluded -> lower score
    B = airport("机场B", 1, 8)
    Bn = [node(B, i) for i in range(1, 9)]
    for i, nid in enumerate(Bn):
        result(nid, 1 if i < 6 else 0)


def test_compute_ranked_high_to_low():
    _seed()
    entries = score_aggregate.compute_airport_scores()
    assert len(entries) == 2
    assert entries[0]["name"] == "机场A"
    assert entries[1]["name"] == "机场B"
    assert entries[0]["score"]["total"] > entries[1]["score"]["total"]


def test_snapshot_persisted_and_trend_readable():
    _seed()
    score_aggregate.record_score_snapshot(batch_id=1)
    trend = score_aggregate.score_trend(days=7)
    assert {a["name"] for a in trend["airports"]} == {"机场A", "机场B"}
    assert len(trend["points"]) == 1
    scores = trend["points"][0]["scores"]
    assert len(scores) == 2
    assert all(v is not None for v in scores.values())

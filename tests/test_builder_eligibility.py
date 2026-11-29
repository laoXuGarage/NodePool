"""Selection rule: business tag + per-business MIN latency ceiling; ceiling changes
re-select without a fresh detection."""
from backend.database import db
from backend.publish import builder


def _seed_airport() -> int:
    return db.execute(
        """INSERT INTO airports (name, url, enabled, interval_minutes, filter_keywords,
           created_at, updated_at) VALUES (?,?,?,?,?,?,?)""",
        ("测试机场", "https://example.com/sub", 1, 0, "[]", db.now(), db.now()),
    )


def _seed_node(airport_id: int, name: str, fingerprint: str) -> int:
    return db.execute(
        """INSERT INTO nodes (airport_id, raw_name, protocol, server, port, fingerprint,
           params, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (airport_id, name, "ss", f"10.0.0.{fingerprint[-1]}", 443, fingerprint, "{}",
         db.now(), db.now()),
    )


def _result(node_id: int, group_id: int, ok: bool, latency: int | None) -> None:
    db.execute(
        """INSERT INTO results (node_id, group_id, batch_id, ok, latency_ms, attempts,
           success_count, error_type, message, ts) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (node_id, group_id, None, 1 if ok else 0, latency, 3, 2 if ok else 0,
         None if ok else "status", None, db.now()),
    )


def _gg_group() -> dict:
    return db.row("SELECT * FROM test_groups WHERE ident='GG'")


def test_eligible_requires_tag_and_latency_within_ceiling():
    airport = _seed_airport()
    group = _gg_group()
    db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (1000, group["id"]))

    a = _seed_node(airport, "A", "fp-a")
    b = _seed_node(airport, "B", "fp-b")
    c = _seed_node(airport, "C", "fp-c")
    _result(a, group["id"], True, 300)
    _result(b, group["id"], True, 1500)   # tagged but over the ceiling
    _result(c, group["id"], False, None)  # no tag

    selected, stats = builder.collect_nodes()
    ids = [n["id"] for n in selected]
    assert ids == [a]
    assert stats["skipped"]["no_pass"] == 2
    passed = selected[0]["passed"]
    assert [g["ident"] for g in passed] == ["GG"]
    assert "GG" in selected[0]["display_name"]


def _group(ident: str) -> dict:
    return db.row("SELECT * FROM test_groups WHERE ident=?", (ident,))


def test_ceiling_change_reselects_without_redetection():
    airport = _seed_airport()
    group = _gg_group()
    b = _seed_node(airport, "B2", "fp-b2")
    _result(b, group["id"], True, 1500)

    db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (1000, group["id"]))
    assert [n["id"] for n in builder.collect_nodes()[0]] == []

    # Raise the ceiling: existing result qualifies immediately, no new detection needed.
    db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (2000, group["id"]))
    selected, _ = builder.collect_nodes()
    assert [n["id"] for n in selected] == [b]


def test_required_groups_are_and_combined():
    airport = _seed_airport()
    gg, yt, gh = _group("GG"), _group("YT"), _group("GH")
    for g in (gg, yt, gh):
        db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (1000, g["id"]))

    n1 = _seed_node(airport, "N1", "fp-n1")   # GG + YT + GH
    n2 = _seed_node(airport, "N2", "fp-n2")   # GG + YT, missing GH
    n3 = _seed_node(airport, "N3", "fp-n3")   # GG only
    _result(n1, gg["id"], True, 300)
    _result(n1, yt["id"], True, 300)
    _result(n1, gh["id"], True, 300)
    _result(n2, gg["id"], True, 300)
    _result(n2, yt["id"], True, 300)
    _result(n2, gh["id"], False, None)
    _result(n3, gg["id"], True, 300)

    # Require GG, YT, GH: every selected business must qualify.
    db.set_setting("sub_required_groups", "GG,YT,GH")
    selected, stats = builder.collect_nodes()
    assert [n["id"] for n in selected] == [n1]
    assert stats["skipped"]["requirement"] == 2

    # Require only GG + GH: N2 lacks GH, N3 lacks GH.
    db.set_setting("sub_required_groups", "GG,GH")
    selected, _ = builder.collect_nodes()
    assert [n["id"] for n in selected] == [n1]

    # Nothing required: fallback to at least one qualifying business.
    db.set_setting("sub_required_groups", "")
    selected, _ = builder.collect_nodes()
    assert sorted(n["id"] for n in selected) == [n1, n2, n3]


def test_required_group_over_ceiling_excludes_node():
    airport = _seed_airport()
    gg, gh = _group("GG"), _group("GH")
    db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (1000, gg["id"]))
    db.execute("UPDATE test_groups SET max_latency=? WHERE id=?", (1000, gh["id"]))
    n1 = _seed_node(airport, "N1", "fp-r1")
    _result(n1, gg["id"], True, 300)
    _result(n1, gh["id"], True, 1500)   # tagged but over GH ceiling

    db.set_setting("sub_required_groups", "GG,GH")
    selected, stats = builder.collect_nodes()
    assert selected == []
    assert stats["skipped"]["requirement"] == 1

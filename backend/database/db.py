"""SQLite access layer: final schema, settings and helpers.

The new repository ships the final schema directly; there are no legacy
ALTER migrations carried over from the old project.
"""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable

from backend import config

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS airports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    interval_minutes INTEGER NOT NULL DEFAULT 60,
    daily_time TEXT,
    filter_keywords TEXT NOT NULL DEFAULT '[]',
    speed_excluded INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT,
    last_success_at TEXT,
    last_status TEXT,
    last_error TEXT,
    node_count INTEGER NOT NULL DEFAULT 0,
    traffic_upload INTEGER NOT NULL DEFAULT 0,
    traffic_download INTEGER NOT NULL DEFAULT 0,
    traffic_total INTEGER NOT NULL DEFAULT 0,
    traffic_expire INTEGER NOT NULL DEFAULT 0,
    traffic_updated_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fetch_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    airport_id INTEGER,
    ts TEXT NOT NULL,
    ok INTEGER NOT NULL,
    node_count INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    message TEXT
);

CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    airport_id INTEGER NOT NULL,
    raw_name TEXT NOT NULL,
    protocol TEXT NOT NULL,
    server TEXT NOT NULL,
    port INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    params TEXT NOT NULL,
    region TEXT,
    latency INTEGER,
    last_tested_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (airport_id, fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_nodes_airport ON nodes (airport_id);
CREATE INDEX IF NOT EXISTS idx_nodes_server ON nodes (server);

CREATE TABLE IF NOT EXISTS airport_filtered_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    airport_id INTEGER NOT NULL,
    raw_name TEXT NOT NULL,
    protocol TEXT NOT NULL,
    server TEXT NOT NULL,
    port INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    params TEXT NOT NULL,
    region TEXT,
    keyword TEXT NOT NULL DEFAULT '',
    admitted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (airport_id, fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_filtered_airport ON airport_filtered_nodes (airport_id);

CREATE TABLE IF NOT EXISTS test_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    ident TEXT NOT NULL,
    url TEXT NOT NULL,
    method TEXT NOT NULL DEFAULT 'GET',
    timeout REAL NOT NULL DEFAULT 8,
    expect_status TEXT NOT NULL DEFAULT '200-399',
    expect_body TEXT NOT NULL DEFAULT '',
    max_latency INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    score_enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_run_at TEXT
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    batch_id INTEGER,
    ok INTEGER NOT NULL,
    latency_ms INTEGER,
    attempts INTEGER NOT NULL DEFAULT 1,
    success_count INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    message TEXT,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_results_node_group ON results (node_id, group_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_results_batch ON results (batch_id);

CREATE TABLE IF NOT EXISTS share_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    batch_id INTEGER,
    reason TEXT NOT NULL DEFAULT 'publish',
    airport_id INTEGER NOT NULL,
    pool_count INTEGER NOT NULL DEFAULT 0,
    published_count INTEGER NOT NULL DEFAULT 0,
    available_count INTEGER NOT NULL DEFAULT 0,
    total_nodes INTEGER NOT NULL DEFAULT 0,
    total_published INTEGER NOT NULL DEFAULT 0,
    total_available INTEGER NOT NULL DEFAULT 0,
    available_known INTEGER NOT NULL DEFAULT 1,
    UNIQUE (ts, airport_id)
);
CREATE INDEX IF NOT EXISTS idx_share_history_ts ON share_history(ts);

CREATE TABLE IF NOT EXISTS score_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    batch_id INTEGER,
    airport_id INTEGER NOT NULL,
    total REAL,
    performance REAL,
    download REAL,
    stability REAL,
    complete INTEGER NOT NULL DEFAULT 1,
    UNIQUE (ts, airport_id)
);
CREATE INDEX IF NOT EXISTS idx_score_history_ts ON score_history(ts);

CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    target_count INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    groups TEXT NOT NULL DEFAULT '[]',
    note TEXT,
    published INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    source TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS speed_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL UNIQUE,
    priority INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    health TEXT NOT NULL DEFAULT 'unknown',
    range_ok INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER,
    last_error TEXT,
    last_check_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_speed_sources_priority ON speed_sources (priority, enabled, health);

CREATE TABLE IF NOT EXISTS speed_source_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    ok INTEGER NOT NULL,
    dns_ms INTEGER,
    connect_ms INTEGER,
    tls_ms INTEGER,
    status_code INTEGER,
    range_ok INTEGER NOT NULL DEFAULT 0,
    content_length INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    message TEXT
);
CREATE INDEX IF NOT EXISTS idx_speed_check_source ON speed_source_checks (source_id, id DESC);

CREATE TABLE IF NOT EXISTS speed_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    confidence TEXT NOT NULL DEFAULT 'none',
    mb_per_s REAL,
    single_mb_per_s REAL,
    multi_mbps REAL,
    single_mbps REAL,
    bytes_total INTEGER NOT NULL DEFAULT 0,
    download_seconds REAL,
    connect_ms INTEGER,
    airport_name TEXT,
    trigger TEXT,
    grade TEXT,
    traffic_limit_bytes INTEGER NOT NULL DEFAULT 0,
    sources_total INTEGER NOT NULL DEFAULT 0,
    sources_ok INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    message TEXT
);
CREATE INDEX IF NOT EXISTS idx_speed_runs_node ON speed_runs (node_id, id DESC);

CREATE TABLE IF NOT EXISTS speed_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    node_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    source_name TEXT NOT NULL DEFAULT '',
    source_region TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    dns_ms INTEGER,
    connect_ms INTEGER,
    tls_ms INTEGER,
    ttfb_ms INTEGER,
    bytes INTEGER NOT NULL DEFAULT 0,
    seconds REAL NOT NULL DEFAULT 0,
    single_mbps REAL,
    multi_mbps REAL,
    status_code INTEGER,
    range_ok INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    message TEXT,
    confidence TEXT NOT NULL DEFAULT 'none'
);
CREATE INDEX IF NOT EXISTS idx_speed_samples_run ON speed_samples (run_id);
CREATE INDEX IF NOT EXISTS idx_speed_samples_node ON speed_samples (node_id, id DESC);
"""


def now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(str(config.DB_PATH), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=30000")
        _local.conn = conn
    return conn


@contextmanager
def transaction():
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reset_connection() -> None:
    """Drop the thread-local handle (needed before/after replacing the database file)."""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        _local.conn = None


def _migrate_score_schema(conn) -> None:
    """One-time upgrades for databases created before the score rework.

    * test_groups gains the independent score switch; disabled tags and the
      ChatGPT compatibility tag start detection-only (score off).
    * score_history swaps the retired availability/qualified columns for
      performance; historical totals are preserved so the trend stays intact.
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(test_groups)")}
    if "score_enabled" not in cols:
        conn.execute("ALTER TABLE test_groups ADD COLUMN score_enabled INTEGER NOT NULL DEFAULT 1")
        conn.execute("UPDATE test_groups SET score_enabled=0 WHERE enabled=0 OR ident='GPT'")
        conn.commit()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(score_history)")}
    if cols and "performance" not in cols:
        conn.executescript("""
            CREATE TABLE score_history_mig (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                batch_id INTEGER,
                airport_id INTEGER NOT NULL,
                total REAL,
                performance REAL,
                download REAL,
                stability REAL,
                complete INTEGER NOT NULL DEFAULT 1,
                UNIQUE (ts, airport_id)
            );
            INSERT INTO score_history_mig
                (ts, batch_id, airport_id, total, download, stability, complete)
                SELECT ts, batch_id, airport_id, total, download, stability, complete
                FROM score_history;
            DROP TABLE score_history;
            ALTER TABLE score_history_mig RENAME TO score_history;
            CREATE INDEX IF NOT EXISTS idx_score_history_ts ON score_history(ts);
        """)
        conn.commit()


def init_db() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = connect()
    conn.executescript(SCHEMA)
    conn.commit()
    _migrate_score_schema(conn)

    for key, value in config.DEFAULT_SETTINGS.items():
        if key == "sub_token":
            continue
        if get(key) is None:
            set_setting(key, value)

    import secrets
    if not get("sub_token"):
        set_setting("sub_token", secrets.token_urlsafe(24))

    # Seed default test groups only on a fresh database
    cur = conn.execute("SELECT COUNT(*) AS c FROM test_groups")
    if cur.fetchone()["c"] == 0:
        for g in config.DEFAULT_GROUPS:
            conn.execute(
                "INSERT INTO test_groups (name, ident, url, method, timeout, expect_status,"
                " expect_body, max_latency, enabled, score_enabled, sort_order, is_default, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (g["name"], g["ident"], g["url"], "GET", 8, g["expect_status"], "",
                 g.get("max_latency", 1000), 1, g.get("score_enabled", 1),
                 g["sort_order"], 1, now()),
            )
        conn.commit()

    # Seed public download-speed sources once.
    cur = conn.execute("SELECT COUNT(*) AS c FROM speed_sources")
    if cur.fetchone()["c"] == 0:
        for src in config.DEFAULT_SPEED_SOURCES:
            conn.execute(
                "INSERT INTO speed_sources (name, region, url, priority, enabled, health,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (src["name"], src["region"], src["url"], src["priority"], 1, "unknown",
                 now(), now()),
            )
        conn.commit()

    # Anything left mid-flight from a previous run must not be treated as live
    conn.execute("UPDATE batches SET status='aborted', finished_at=? WHERE status='running'", (now(),))
    conn.commit()


def get(key: str, default: str | None = None) -> str | None:
    row = connect().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def get_int(key: str, default: int = 0) -> int:
    try:
        return int(float(get(key, str(default)) or default))
    except (TypeError, ValueError):
        return default


def set_setting(key: str, value: Any) -> None:
    if isinstance(value, bool):
        value = "1" if value else "0"
    conn = connect()
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )
    conn.commit()


def rows(sql: str, params: Iterable = ()) -> list[dict]:
    conn = connect()
    return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def row(sql: str, params: Iterable = ()) -> dict | None:
    conn = connect()
    r = conn.execute(sql, tuple(params)).fetchone()
    return dict(r) if r else None


def execute(sql: str, params: Iterable = ()) -> int:
    conn = connect()
    cur = conn.execute(sql, tuple(params))
    conn.commit()
    return cur.lastrowid


def append_log(level: str, source: str, message: str) -> None:
    try:
        conn = connect()
        conn.execute(
            "INSERT INTO logs (ts, level, source, message) VALUES (?,?,?,?)",
            (now(), level.upper(), source, message[:2000]),
        )
        conn.commit()
        keep = get_int("history_days", 30)
        conn.execute(
            "DELETE FROM logs WHERE ts < datetime('now', ?)", (f"-{max(keep, 7)} days",)
        )
        conn.commit()
    except Exception:  # logging must never break the caller
        pass


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default

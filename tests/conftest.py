"""Shared pytest fixtures: isolated temp data directory per session."""
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="nodepool-test-"))
os.environ.setdefault("NODEPOOL_DATA_DIR", str(_tmp / "data"))
os.environ.setdefault("NODEPOOL_CONFIG_DIR", str(_tmp / "config"))
os.environ.setdefault("NODEPOOL_LOG_DIR", str(_tmp / "logs"))
os.environ.setdefault("NODEPOOL_BACKUP_DIR", str(_tmp / "backup"))
os.environ.setdefault("NODEPOOL_TEST_ENGINE", "tcp")

import pytest  # noqa: E402

from backend.database import db  # noqa: E402


@pytest.fixture(autouse=True)
def _init_db():
    db.init_db()
    for table in ("results", "nodes", "airport_filtered_nodes", "airports",
                  "share_history", "batches", "fetch_logs", "speed_runs", "speed_samples"):
        db.execute(f"DELETE FROM {table}")
    db.set_setting("sub_required_groups", "")
    yield

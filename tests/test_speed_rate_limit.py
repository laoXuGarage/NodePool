"""Speed rate-limit (MB/s) setting parsing."""
from backend.database import db
from backend.speed import speedtest


def test_rate_limit_zero_means_unlimited():
    db.set_setting("speed_rate_limit_mb_s", "0")
    settings = speedtest._settings()
    assert settings["rate_limit_bytes_per_s"] == 0


def test_rate_limit_parsed_to_bytes_per_second():
    db.set_setting("speed_rate_limit_mb_s", "10")
    settings = speedtest._settings()
    assert abs(settings["rate_limit_bytes_per_s"] - 10 * 1048576) < 1


def test_rate_limit_absent_defaults_to_unlimited():
    db.execute("DELETE FROM settings WHERE key='speed_rate_limit_mb_s'")
    settings = speedtest._settings()
    assert settings["rate_limit_bytes_per_s"] == 0

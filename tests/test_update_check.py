"""Update check: version-number comparison only."""
from backend.api.routers import system


def test_parse_version_strips_v_prefix():
    assert system._parse_version("v1.006") == (1, 6)
    assert system._parse_version("1.007") == (1, 7)


def test_is_newer_only_compares_version_numbers():
    assert system._is_newer("v1.007", "v1.006") is True
    assert system._is_newer("v1.006", "v1.006") is False
    assert system._is_newer("v1.006", "v1.007") is False


def test_is_newer_handles_uneven_segments():
    assert system._is_newer("v1.10", "v1.9") is True
    assert system._is_newer("v2.0", "v1.99") is True


def test_is_newer_rejects_unknown_versions():
    assert system._is_newer(None, "v1.006") is False
    assert system._is_newer("latest", "v1.006") is False

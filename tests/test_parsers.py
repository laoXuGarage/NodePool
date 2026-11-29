"""Parser contract: basic protocol links parse and re-export."""
import base64

from backend.parsers import subscription as sp


def _ss_link() -> str:
    userinfo = base64.urlsafe_b64encode(b"aes-128-gcm:pw@1.2.3.4:443").decode().rstrip("=")
    return f"ss://{userinfo}#香港01"


def test_parse_ss_link():
    nodes, errors, stats = sp.parse_text_full(_ss_link())
    assert len(nodes) == 1
    node = nodes[0]
    assert node["protocol"] == "ss"
    assert node["server"] == "1.2.3.4"
    assert node["port"] == 443
    assert node["raw_name"] == "香港01"
    assert node["params"]["cipher"] == "aes-128-gcm"


def test_clash_proxy_and_uri_roundtrip():
    nodes, _, _ = sp.parse_text_full(_ss_link())
    node = nodes[0]
    proxy = sp.clash_proxy(node, node["raw_name"])
    assert proxy["type"] == "ss"
    assert proxy["server"] == "1.2.3.4"
    uri = sp.to_uri(node)
    assert uri.startswith("ss://")
    assert "1.2.3.4:443" in uri

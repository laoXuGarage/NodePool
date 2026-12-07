"""Parser contract: basic protocol links parse and re-export."""
import base64

from backend.parsers import subscription as sp
from backend.publish import builder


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


def _vless_node(params: dict) -> dict:
    return {"raw_name": "美国高速01", "protocol": "vless", "server": "cfyes.example.xyz",
            "port": 443, "params": params, "fingerprint": "fp1", "region": "US"}


def _ws_tls_proxy(reality_opts=None) -> dict:
    proxy = {
        "name": "美国高速01", "type": "vless", "server": "cfyes.example.xyz", "port": 443,
        "uuid": "6dbb5837-8532-4132-a708-40b9c270f079", "tls": True, "network": "ws",
        "ws-opts": {"path": "/liangxin/us", "headers": {"Host": "lx-us1.example.xyz"}},
    }
    if reality_opts is not None:
        proxy["reality-opts"] = reality_opts
    return proxy


def test_clash_tls_ws_without_reality_opts_not_marked_reality():
    node = sp.clash_to_node(_ws_tls_proxy())
    assert node is not None
    assert node["params"]["security"] == "tls"
    assert not node["params"].get("publicKey")
    assert not node["params"].get("shortId")

    proxy = sp.clash_proxy(node, node["raw_name"])
    assert "reality-opts" not in proxy
    uri = sp.to_uri(node)
    assert "pbk=" not in uri
    assert "security=tls" in uri


def test_clash_reality_with_public_key_kept():
    node = sp.clash_to_node(_ws_tls_proxy(
        {"public-key": "ypy2n5s98wb2NQfVnOG_nvyXk329g_PAZCTerKcMi28", "short-id": "6afd82c0"}))
    assert node["params"]["security"] == "reality"
    assert node["params"]["publicKey"].startswith("ypy2")
    assert node["params"]["shortId"] == "6afd82c0"

    proxy = sp.clash_proxy(node, node["raw_name"])
    assert proxy["reality-opts"]["public-key"].startswith("ypy2")
    uri = sp.to_uri(node)
    assert "pbk=ypy2" in uri
    assert "security=reality" in uri


def test_stale_reality_without_public_key_falls_back_to_tls():
    # 历史脏数据：被误标 reality 但公钥为空，发布出口必须回退普通 TLS
    node = _vless_node({"uuid": "6dbb5837-8532-4132-a708-40b9c270f079", "network": "ws",
                        "security": "reality", "publicKey": "", "shortId": "",
                        "sni": "lx-us1.example.xyz", "path": "/liangxin/us",
                        "host": "lx-us1.example.xyz"})
    proxy = sp.clash_proxy(node, node["raw_name"])
    assert "reality-opts" not in proxy

    uri = sp.to_uri(node)
    assert "pbk=" not in uri
    assert "security=tls" in uri

    loon = builder._loon_uri(node)
    assert "pbk=" not in loon
    assert "security=tls" in loon


def test_vless_link_reality_without_pbk_falls_back_to_tls():
    link = ("vless://6dbb5837-8532-4132-a708-40b9c270f079@cfyes.example.xyz:443"
            "?security=reality&type=ws&sni=lx-us1.example.xyz&path=/liangxin/us"
            "&host=lx-us1.example.xyz#美国高速01")
    nodes, _, _ = sp.parse_text_full(link)
    assert len(nodes) == 1
    assert nodes[0]["params"]["security"] == "tls"
    assert not nodes[0]["params"].get("publicKey")


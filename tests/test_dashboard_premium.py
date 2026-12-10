"""优质节点统计口径：启用机场内、最近一轮通过、且通过业务平均延迟 ≤ 阈值。"""
from backend.api.routes import premium_node_count


def _per(*pairs):
    return {i + 1: {"ok": ok, "latency_ms": lat} for i, (ok, lat) in enumerate(pairs)}


def test_premium_counts_low_latency_passed_nodes():
    results = {
        1: _per((True, 100), (True, 200)),    # 平均 150 → 优质
        2: _per((True, 300), (True, 400)),    # 平均 350 → 否
        3: _per((False, None), (True, 200)),  # 只按通过业务算 → 优质
        4: _per((False, None)),               # 无通过 → 否
        5: _per((True, None)),                # 通过但无延迟数据 → 否
    }
    assert premium_node_count({1, 2, 3, 4, 5}, results, 250) == 2


def test_premium_ignores_nodes_outside_pool():
    results = {1: _per((True, 100)), 9: _per((True, 50))}
    assert premium_node_count({1}, results, 250) == 1


def test_premium_boundary_inclusive():
    results = {1: _per((True, 250)), 2: _per((True, 251))}
    assert premium_node_count({1, 2}, results, 250) == 1


def test_premium_empty_results():
    assert premium_node_count(set(), {}, 250) == 0

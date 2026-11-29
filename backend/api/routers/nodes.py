"""Node pool read views and on-demand single-node detection."""
from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import protected
from backend.database import db
from backend.detect import service as detect_service
from backend.models.schemas import NodeTestIn
from backend.publish import builder
from backend.speed import speedtest

router = APIRouter(prefix="/nodes")


def _node_view(node: dict, groups: dict, results: dict, speeds: dict) -> dict:
    per_group = results.get(node["id"], {})
    passed_idents = [g["ident"] for gid, g in groups.items()
                     if per_group.get(gid, {}).get("ok")]
    display = (f"{node['airport_name']}{builder.NAME_SEP}"
               f"{builder.TAG_SEP.join(passed_idents)}{builder.NAME_SEP}{node['raw_name']}"
               if passed_idents
               else f"{node['airport_name']}{builder.NAME_SEP}{node['raw_name']}")
    state = speeds.get(node["id"]) or {}
    if state:
        state["multi_mbps"] = state.get("mbps")
    node["display_name"] = speedtest.apply_speed_prefix(
        display, state.get("marker") or speedtest.PENDING_PREFIX)
    node["speed"] = state
    node["results"] = {
        str(gid): {**res, "ident": groups.get(gid, {}).get("ident", "?")}
        for gid, res in per_group.items() if gid in groups
    }
    node["passed_idents"] = passed_idents
    node["passed_idents_count"] = len(passed_idents)
    latency_values = [r["latency_ms"] for r in per_group.values() if r.get("latency_ms")]
    node["latency"] = min(latency_values) if latency_values else (node.get("latency") or 0)
    return node


@router.get("", dependencies=protected)
async def list_nodes(q: str = "", airport_id: int | None = None, protocol: str | None = None,
                     group_id: str | None = None,
                     tags: str | None = None, speed: str | None = None,
                     passed: str | None = None, limit: int = 200, offset: int = 0,
                     sort: str = "latency"):
    nodes = db.rows(
        """SELECT n.*, a.name AS airport_name FROM nodes n
           JOIN airports a ON a.id=n.airport_id WHERE a.enabled=1"""
    )
    groups = {g["id"]: g for g in db.rows("SELECT * FROM test_groups ORDER BY sort_order, id")}
    results = builder.latest_results()
    speeds = speedtest.speed_map()
    items = [_node_view(n, groups, results, speeds) for n in nodes]

    hit_mode = (passed or "").strip().lower() in ("0", "no", "fail", "miss", "missed")
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]
    speed_tags: set[str] = set()
    if speed not in (None, ""):
        try:
            speed_tags = builder.parse_speed_filter_tags(speed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    group_key: str | None = None
    if group_id not in (None, "", "0"):
        raw_gid = str(group_id).strip()
        if raw_gid.isdigit() and int(raw_gid) in groups:
            group_key = str(int(raw_gid))
        else:
            match = next((g for g in groups.values() if g["ident"] == raw_gid), None)
            group_key = str(match["id"]) if match else "__missing__"

    def keep(node: dict) -> bool:
        if q:
            hay = f"{node['display_name']} {node['raw_name']} {node['server']} {node['protocol']}"
            if q.lower() not in hay.lower():
                return False
        if airport_id and node["airport_id"] != airport_id:
            return False
        if protocol and (node["protocol"] or "").lower() != protocol.lower():
            return False
        if group_key:
            res = node["results"].get(group_key)
            ok = bool(res.get("ok")) if res else False
            if hit_mode:
                if ok:
                    return False
            elif not ok:
                return False
        if tag_list:
            node_idents = set(node["passed_idents"])
            if not all(t in node_idents for t in tag_list):
                return False
        if speed_tags and builder.speed_tag(node["speed"]) not in speed_tags:
            return False
        if passed == "qualified" and not node["passed_idents_count"]:
            return False
        if passed == "untagged" and node["passed_idents_count"]:
            return False
        return True

    items = [n for n in items if keep(n)]
    if sort == "latency":
        items.sort(key=lambda n: (n["latency"] if n["latency"] else 10 ** 6))
    elif sort == "name":
        items.sort(key=lambda n: n["display_name"] or "")
    elif sort == "tested":
        items.sort(key=lambda n: (n["last_tested_at"] or ""), reverse=True)
    elif sort == "tags":
        items.sort(key=lambda n: -n["passed_idents_count"])
    else:
        items.sort(key=lambda n: n["id"])
    total = len(items)
    return {"total": total, "items": items[offset:offset + max(1, min(limit, 1000))],
            "protocols": sorted({n["protocol"] for n in nodes})}


@router.get("/{node_id}", dependencies=protected)
async def node_detail(node_id: int):
    node = db.row("""SELECT n.*, a.name AS airport_name FROM nodes n
                     JOIN airports a ON a.id=n.airport_id WHERE n.id=?""", (node_id,))
    if not node:
        raise HTTPException(status_code=404, detail="节点不存在")
    node["params"] = db.loads(node.get("params"), {})
    node["history"] = db.rows(
        """SELECT r.*, g.name AS group_name, g.ident FROM results r
           LEFT JOIN test_groups g ON g.id=r.group_id
           WHERE r.node_id=? ORDER BY r.id DESC LIMIT 60""", (node_id,))
    groups = {g["id"]: g for g in db.rows("SELECT * FROM test_groups")}
    results = builder.latest_results()
    speeds = speedtest.speed_map()
    node = _node_view(node, groups, results, speeds)
    node["speed_history"] = speedtest.node_history(node_id, 10)
    return node


@router.post("/{node_id}/test", dependencies=protected)
async def test_node(node_id: int, payload: NodeTestIn | None = None):
    """On-demand detection for one node, then republish from fresh results.

    Republish is a full re-filter over the pool: qualifying nodes enter the
    subscription, others keep their prior state; this never overwrites the
    rest of the published list with only the tested node.
    """
    result = await detect_service.test_single_node(
        node_id, payload.group_ids if payload else None)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "节点检测失败")
    try:
        builder.publish(reason="single-node")
    except Exception as exc:
        db.append_log("WARN", "下发", f"单点补测后自动下发失败：{exc}")
    return result

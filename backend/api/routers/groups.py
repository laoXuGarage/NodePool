"""Business tag (test group) management.

A tag records business access capability. Its ``max_latency`` is the per-business
publish ceiling applied at selection time; changing it does not require a re-detect.
"""
from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import protected
from backend.database import db
from backend.models.schemas import GroupIn, GroupPatch

router = APIRouter(prefix="/groups")


def _group_stats() -> list[dict]:
    groups = db.rows("SELECT * FROM test_groups ORDER BY sort_order, id")
    for group in groups:
        row = db.row(
            """SELECT COUNT(*) AS c FROM (
                   SELECT r.node_id FROM results r
                   JOIN (SELECT node_id, MAX(id) AS mx FROM results WHERE group_id=? GROUP BY node_id) m
                     ON m.node_id = r.node_id AND m.mx = r.id
                   JOIN nodes n ON n.id = r.node_id
                   JOIN airports a ON a.id = n.airport_id AND a.enabled = 1
                   WHERE r.ok = 1) t""",
            (group["id"],),
        )
        group["passed"] = row["c"] if row else 0
    return groups


def _group_payload(g: dict) -> dict:
    return {**g, "enabled": bool(g["enabled"]),
            "score_enabled": bool(g.get("score_enabled", 1)),
            "is_default": bool(g["is_default"])}


def _check_switch_combo(enabled: bool, score_enabled: bool) -> None:
    """A tag without detection must never feed the score."""
    if score_enabled and not enabled:
        raise HTTPException(
            status_code=400,
            detail="不允许「标签禁用、评分启用」：请先启用该检测标签，或同时关闭其评分开关")


@router.get("", dependencies=protected)
async def list_groups():
    return [_group_payload(g) for g in _group_stats()]


@router.post("", dependencies=protected)
async def create_group(payload: GroupIn):
    if db.row("SELECT id FROM test_groups WHERE ident=?", (payload.ident,)):
        raise HTTPException(status_code=400, detail="标识已被其他业务标签使用")
    _check_switch_combo(payload.enabled, payload.score_enabled)
    group_id = db.execute(
        """INSERT INTO test_groups (name, ident, url, method, timeout, expect_status, expect_body,
           max_latency, enabled, score_enabled, sort_order, is_default, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (payload.name, payload.ident.strip(), payload.url, payload.method.upper(),
         payload.timeout, payload.expect_status, payload.expect_body, payload.max_latency,
         int(payload.enabled), int(payload.score_enabled), payload.sort_order, 0, db.now()),
    )
    db.append_log("INFO", "业务标签", f"新增业务标签：{payload.name}/{payload.ident}")
    return _group_payload(db.row("SELECT * FROM test_groups WHERE id=?", (group_id,)))


@router.patch("/{group_id}", dependencies=protected)
async def update_group(group_id: int, payload: GroupPatch):
    group = db.row("SELECT * FROM test_groups WHERE id=?", (group_id,))
    if not group:
        raise HTTPException(status_code=404, detail="业务标签不存在")
    data = payload.model_dump(exclude_unset=True)
    if "ident" in data and data["ident"]:
        if db.row("SELECT id FROM test_groups WHERE ident=? AND id<>?", (data["ident"], group_id)):
            raise HTTPException(status_code=400, detail="标识已被其他业务标签使用")
    for key, value in data.items():
        if value is None:
            continue
        if key in ("enabled", "score_enabled"):
            group[key] = int(bool(value))
        elif key == "method":
            group[key] = str(value).upper()
        else:
            group[key] = value
    _check_switch_combo(bool(group["enabled"]), bool(group.get("score_enabled", 1)))
    db.execute(
        """UPDATE test_groups SET name=?, ident=?, url=?, method=?, timeout=?, expect_status=?,
           expect_body=?, max_latency=?, enabled=?, score_enabled=?, sort_order=? WHERE id=?""",
        (group["name"], group["ident"], group["url"], group["method"], group["timeout"],
         group["expect_status"], group["expect_body"], group["max_latency"],
         group["enabled"], group.get("score_enabled", 1), group["sort_order"], group_id),
    )
    return _group_payload(db.row("SELECT * FROM test_groups WHERE id=?", (group_id,)))


@router.delete("/{group_id}", dependencies=protected)
async def delete_group(group_id: int):
    group = db.row("SELECT * FROM test_groups WHERE id=?", (group_id,))
    if not group:
        raise HTTPException(status_code=404, detail="业务标签不存在")
    if group["is_default"]:
        raise HTTPException(status_code=400, detail="默认业务标签不能删除，请改为停用")
    db.execute("DELETE FROM test_groups WHERE id=?", (group_id,))
    db.execute("DELETE FROM results WHERE group_id=?", (group_id,))
    db.append_log("WARN", "业务标签", f"删除业务标签：{group['name']}")
    return {"ok": True}

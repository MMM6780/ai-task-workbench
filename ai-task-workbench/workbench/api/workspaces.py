"""工作区接口：列出 / 新建工作区文件夹，切换当前工作区（存 config/ui-state.json）。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/workspaces | - | 列出 workspaces/ 下的工作区与当前选中项 |
| POST | /api/workspaces | {name, id?, description?} | 新建工作区文件夹 |
| POST | /api/workspaces/select | {id} | 切换当前工作区（持久化到 ui-state.json） |
| GET  | /api/ui-state | - | 读取界面状态（当前工作区、主题等） |
| POST | /api/ui-state | {…} | 合并保存界面状态 |
"""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from .http import ApiError, Request, Router
from ..services.layout import (
    DEFAULT_WORKSPACE_ID,
    _WS_ID_RE,
    ensure_workspace,
    list_workspaces,
)

if TYPE_CHECKING:  # 仅类型标注用，避免与 services 循环导入
    from ..services.engine import Workbench


def read_ui_state(wb: "Workbench") -> dict:
    p = wb.config.ui_state_path
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def write_ui_state(wb: "Workbench", patch: dict) -> dict:
    state = read_ui_state(wb)
    state.update({k: v for k, v in patch.items() if k in ("active_workspace", "theme", "board_view")})
    p = wb.config.ui_state_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def register(router: Router, wb: "Workbench") -> None:
    def list_ws(_req: Request) -> dict:
        state = read_ui_state(wb)
        return {"ok": True, "workspaces": list_workspaces(wb.config),
                "active": state.get("active_workspace") or DEFAULT_WORKSPACE_ID}

    def create_ws(req: Request) -> dict:
        body = req.body or {}
        name = (body.get("name") or "").strip()
        if not name:
            raise ApiError("工作区名称不能为空", 400)
        wid = (body.get("id") or "").strip()
        if wid and not _WS_ID_RE.match(wid):
            raise ApiError("工作区 id 只能包含字母、数字、下划线和连字符（1~40 位）", 400)
        if not wid:
            wid = "ws-" + format(int(time.time() * 1000), "x")[-8:]
        if (wb.config.workspaces_dir / wid).exists():
            raise ApiError("工作区已存在", 409)
        ensure_workspace(wb.config, wid, name, (body.get("description") or "").strip())
        return {"ok": True, "workspace": next(w for w in list_workspaces(wb.config) if w["id"] == wid)}

    def select_ws(req: Request) -> dict:
        wid = ((req.body or {}).get("id") or "").strip()
        if not (wb.config.workspaces_dir / wid).is_dir():
            raise ApiError("工作区不存在", 404)
        write_ui_state(wb, {"active_workspace": wid})
        return {"ok": True, "active": wid}

    def get_ui_state(_req: Request) -> dict:
        return {"ok": True, "state": read_ui_state(wb)}

    def post_ui_state(req: Request) -> dict:
        return {"ok": True, "state": write_ui_state(wb, req.body or {})}

    router.get("/api/workspaces", list_ws)
    router.post("/api/workspaces", create_ws)
    router.post("/api/workspaces/select", select_ws)
    router.get("/api/ui-state", get_ui_state)
    router.post("/api/ui-state", post_ui_state)

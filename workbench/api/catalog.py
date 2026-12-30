"""目录接口：团队编制、模型提供方、API 密钥。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET    | /api/teams | - | 团队列表（含角色） |
| POST   | /api/teams | {name, description?, roles?} | 新建团队 |
| GET    | /api/providers | - | 提供方列表（不返回密钥） |
| POST   | /api/providers | {name, capability, adapter, base_url?, model?, config?, needs_key?, sort_order?} | 新增提供方 |
| PATCH  | /api/providers/{provider_id} | {name?, base_url?, model?, capability?, config?, enabled?} | 修改提供方（协议/单价/流式等） |
| POST   | /api/providers/toggle | {id, enabled} | 启用 / 停用提供方 |
| DELETE | /api/providers/{provider_id} | - | 删除提供方（连同其密钥） |
| GET    | /api/keys | - | 密钥列表（仅显示尾号提示） |
| POST   | /api/keys | {provider_id, label?, secret, weight?} | 新增密钥（加密入库） |
| DELETE | /api/keys/{key_id} | - | 删除密钥 |
| POST   | /api/keys/{key_id}/enable | - | 重新启用被冷却/禁用的密钥 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import Request, Router

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    """把团队 / 提供方 / 密钥路由挂到路由表。"""

    # ---------- 团队 ----------
    def list_teams(req: Request) -> dict:
        return {"ok": True, "teams": wb.list_teams()}

    def create_team(req: Request) -> dict:
        tid = wb.create_team(
            req.body.get("name") or "",
            req.body.get("description") or "",
            req.body.get("roles"),
        )
        return {"ok": True, "id": tid}

    def add_role(req: Request) -> dict:
        rid = wb.add_team_role(int(req.params["team_id"]), req.body or {})
        return {"ok": True, "id": rid}

    # ---------- 提供方 ----------
    def list_providers(req: Request) -> dict:
        return {"ok": True, "providers": wb.list_providers()}

    def add_provider(req: Request) -> dict:
        pid = wb.add_provider(
            req.body.get("name") or "",
            req.body.get("capability") or "text",
            req.body.get("adapter") or "llm",
            req.body.get("base_url") or None,
            req.body.get("model") or None,
            req.body.get("config") or {},
            req.body.get("needs_key"),
            int(req.body.get("sort_order") or 50),
        )
        return {"ok": True, "id": pid}

    def toggle_provider(req: Request) -> dict:
        wb.toggle_provider(int(req.body.get("id") or 0), bool(req.body.get("enabled")))
        return {"ok": True}

    def update_provider(req: Request) -> dict:
        provider = wb.update_provider(int(req.params["provider_id"]), req.body or {})
        return {"ok": True, "provider": provider}

    def delete_provider(req: Request) -> dict:
        wb.delete_provider(int(req.params["provider_id"]))
        return {"ok": True}

    # ---------- 密钥 ----------
    def list_keys(req: Request) -> dict:
        return {"ok": True, "keys": wb.list_keys()}

    def add_key(req: Request) -> dict:
        key = wb.add_key(
            int(req.body.get("provider_id") or 0),
            req.body.get("label") or "默认",
            req.body.get("secret") or "",
            int(req.body.get("weight") or 1),
        )
        return {"ok": True, "key": key}

    def delete_key(req: Request) -> dict:
        wb.delete_key(int(req.params["key_id"]))
        return {"ok": True}

    def enable_key(req: Request) -> dict:
        wb.re_enable_key(int(req.params["key_id"]))
        return {"ok": True}

    router.get("/api/teams", list_teams)
    router.post("/api/teams", create_team)
    router.post("/api/teams/{team_id}/roles", add_role)
    router.get("/api/providers", list_providers)
    router.post("/api/providers", add_provider)
    router.patch("/api/providers/{provider_id}", update_provider)
    router.post("/api/providers/toggle", toggle_provider)
    router.delete("/api/providers/{provider_id}", delete_provider)
    router.get("/api/keys", list_keys)
    router.post("/api/keys", add_key)
    router.delete("/api/keys/{key_id}", delete_key)
    router.post("/api/keys/{key_id}/enable", enable_key)

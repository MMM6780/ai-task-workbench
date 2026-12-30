"""目录接口：团队编制、模型提供方、API 密钥。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET    | /api/teams | - | 团队列表（含角色） |
| POST   | /api/teams | {name, description?, roles?} | 新建团队 |
| GET    | /api/teams/{team_id} | - | 团队详情（含角色） |
| PATCH  | /api/teams/{team_id} | {name?, description?} | 修改团队名称 / 说明 |
| DELETE | /api/teams/{team_id} | - | 删除自定义团队（内置团队不可删） |
| POST   | /api/teams/{team_id}/copy | {name?} | 复制团队为自定义模板 |
| PATCH  | /api/teams/{team_id}/roles/{role_id} | {name?, duty?, capability?, prompt?, tools?, input_artifacts?, output_artifacts?} | 修改角色 |
| DELETE | /api/teams/{team_id}/roles/{role_id} | - | 删除角色 |
| GET    | /api/task-templates | - | 任务模板列表 |
| POST   | /api/task-templates | {id?, name, description?, team_id?, approval_template?} | 新建 / 保存任务模板 |
| DELETE | /api/task-templates/{template_id} | - | 删除任务模板 |
| GET    | /api/providers | - | 提供方列表（不返回密钥） |
| POST   | /api/providers | {name, capability, adapter, base_url?, model?, config?, needs_key?, sort_order?} | 新增提供方 |
| PATCH  | /api/providers/{provider_id} | {name?, base_url?, model?, capability?, config?, enabled?} | 修改提供方（协议/单价/流式等） |
| POST   | /api/providers/toggle | {id, enabled} | 启用 / 停用提供方 |
| DELETE | /api/providers/{provider_id} | - | 删除提供方（连同其密钥） |
| GET    | /api/keys | - | 密钥列表（仅显示尾号提示） |
| POST   | /api/keys | {provider_id, label?, secret, weight?} | 新增密钥（加密入库） |
| DELETE | /api/keys/{key_id} | - | 删除密钥 |
| POST   | /api/keys/{key_id}/enable | - | 重新启用被冷却/禁用的密钥 |
| GET    | /api/cases?q=&limit=5 | - | 案例库关键词检索（easyeda-agent 802 套案例目录，仅参考非证据） |
| GET    | /api/cases/library | - | 案例库概况（是否可用、条数、路径） |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import ApiError, Request, Router

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    """把团队 / 提供方 / 密钥路由挂到路由表。"""

    # ---------- 团队 ----------
    def list_teams(req: Request) -> dict:
        return {"ok": True, "teams": wb.list_teams(), "eda_template": wb.eda_template_status()}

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

    def get_team(req: Request) -> dict:
        team = wb.get_team(int(req.params["team_id"]))
        if not team:
            raise ApiError("团队不存在", 404)
        return {"ok": True, "team": team}

    def update_team(req: Request) -> dict:
        team = wb.update_team(int(req.params["team_id"]), req.body or {})
        return {"ok": True, "team": team}

    def delete_team(req: Request) -> dict:
        wb.delete_team(int(req.params["team_id"]))
        return {"ok": True}

    def copy_team(req: Request) -> dict:
        tid = wb.copy_team(int(req.params["team_id"]), (req.body or {}).get("name"))
        return {"ok": True, "id": tid, "team": wb.get_team(tid)}

    def update_role(req: Request) -> dict:
        role = wb.update_team_role(int(req.params["team_id"]), int(req.params["role_id"]), req.body or {})
        return {"ok": True, "role": role}

    def delete_role(req: Request) -> dict:
        wb.delete_team_role(int(req.params["team_id"]), int(req.params["role_id"]))
        return {"ok": True}

    # ---------- 团队模板文件夹（投影 / 导入） ----------
    def list_team_folders(req: Request) -> dict:
        from ..services import team_files
        return {"ok": True, "folders": team_files.list_team_folders(wb.config), "dir": str(wb.config.teams_dir)}

    def export_team(req: Request) -> dict:
        team = wb.get_team(int(req.params["team_id"]))
        if not team:
            raise ApiError("团队不存在", 404)
        path = wb.sync_team_folder(int(req.params["team_id"]))
        if not path:
            raise ApiError("团队导出失败，请查看审计日志", 500)
        return {"ok": True, "path": path}

    def import_team(req: Request) -> dict:
        from ..services import team_files
        folder = (req.body or {}).get("folder") or ""
        tid = team_files.import_team_folder(wb, folder, (req.body or {}).get("name"))
        return {"ok": True, "id": tid, "team": wb.get_team(tid)}

    # ---------- 任务模板库 ----------
    def list_task_templates(req: Request) -> dict:
        return {"ok": True, "templates": wb.list_task_templates()}

    def save_task_template(req: Request) -> dict:
        tpl = wb.save_task_template(req.body or {})
        return {"ok": True, "template": tpl}

    def delete_task_template(req: Request) -> dict:
        wb.delete_task_template(str(req.params["template_id"]))
        return {"ok": True}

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

    def rotate_key(req: Request) -> dict:
        key = wb.rotate_key(int(req.params["key_id"]), req.body.get("secret") or "")
        return {"ok": True, "key": key}

    # ---------- 案例库（Phase 3.2） ----------
    def case_library(req: Request) -> dict:
        return {"ok": True, "library": wb.case_library()}

    def search_cases(req: Request) -> dict:
        q = (req.query.get("q") or "").strip()
        try:
            limit = int(req.query.get("limit") or 5)
        except ValueError:
            raise ApiError("limit 必须是数字", 400)
        return {"ok": True, "q": q, "cases": wb.search_cases(q, limit=limit)}

    router.get("/api/teams", list_teams)
    router.post("/api/teams", create_team)
    router.get("/api/teams/{team_id}", get_team)
    router.patch("/api/teams/{team_id}", update_team)
    router.delete("/api/teams/{team_id}", delete_team)
    router.post("/api/teams/{team_id}/copy", copy_team)
    router.post("/api/teams/{team_id}/roles", add_role)
    router.patch("/api/teams/{team_id}/roles/{role_id}", update_role)
    router.delete("/api/teams/{team_id}/roles/{role_id}", delete_role)
    router.get("/api/team-folders", list_team_folders)
    router.post("/api/teams/{team_id}/export", export_team)
    router.post("/api/teams/import", import_team)
    router.get("/api/task-templates", list_task_templates)
    router.post("/api/task-templates", save_task_template)
    router.delete("/api/task-templates/{template_id}", delete_task_template)
    router.get("/api/providers", list_providers)
    router.post("/api/providers", add_provider)
    router.patch("/api/providers/{provider_id}", update_provider)
    router.post("/api/providers/toggle", toggle_provider)
    router.delete("/api/providers/{provider_id}", delete_provider)
    router.get("/api/keys", list_keys)
    router.post("/api/keys", add_key)
    router.delete("/api/keys/{key_id}", delete_key)
    router.post("/api/keys/{key_id}/enable", enable_key)
    router.post("/api/keys/{key_id}/rotate", rotate_key)
    router.get("/api/cases/library", case_library)
    router.get("/api/cases", search_cases)

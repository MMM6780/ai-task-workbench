"""任务接口：看板列表、任务详情、提交需求、四关审批动作。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/tasks | - | 任务列表，?limit=100 |
| GET  | /api/tasks/{task_id} | - | 任务详情（含子任务、审批记录、执行日志、报告） |
| POST | /api/tasks | {title, description, team_id?} | 提交需求 |
| POST | /api/tasks/{task_id}/approve | {opinion?} | 审批通过（G1~G4 通用） |
| GET  | /api/tasks/{task_id}/delivery | - | 下载交付包 zip（仅「已完成」任务可导出，否则 400） |
| POST | /api/tasks/{task_id}/reject | {target, opinion?} | 驳回到指定节点 |
| POST | /api/tasks/{task_id}/supplement | {opinion} | 补充信息重做本关前置 |
| POST | /api/tasks/{task_id}/intervene | {action: pause\\|resume} | 暂停 / 恢复 |
| POST | /api/tasks/{task_id}/resume | - | 受阻 / 暂停任务继续执行（断点续跑） |
| POST | /api/tasks/{task_id}/cancel | {opinion?} | 取消任务 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import ApiError, FileResponse, Request, Router

if TYPE_CHECKING:  # 仅类型标注用，避免与 services 循环导入
    from ..services.engine import Workbench


def _require_task(wb: "Workbench", task_id: str) -> dict:
    detail = wb.task_detail(task_id)
    if not detail:
        raise ApiError("任务不存在", 404)
    return detail


def _done(wb: "Workbench", task: dict) -> dict:
    """审批动作统一返回最新任务详情。"""
    return {"ok": True, "task": wb.task_detail(task["id"])}


def register(router: Router, wb: "Workbench") -> None:
    """把任务相关路由挂到路由表。"""

    def list_tasks(req: Request) -> dict:
        result = wb.search_tasks(
            q=req.query.get("q") or "",
            status=req.query.get("status") or "",
            limit=int(req.query.get("limit", 100) or 100),
            offset=int(req.query.get("offset", 0) or 0),
            workspace_id=req.query.get("workspace") or "",
        )
        return {"ok": True, **result}

    def get_task(req: Request) -> dict:
        return {"ok": True, "task": _require_task(wb, req.params["task_id"])}

    def create_task(req: Request) -> dict:
        body = req.body or {}
        title = body.get("title") or ""
        description = body.get("description") or ""
        team_id = body.get("team_id") or None
        approval = body.get("approval_template")
        template_id = body.get("template_id")
        if template_id:
            tpl = next((t for t in wb.list_task_templates() if t.get("id") == template_id), None)
            if not tpl:
                raise ApiError("任务模板不存在", 404)
            if not description:
                description = tpl.get("description") or ""
            if not team_id:
                team_id = tpl.get("team_id")
            if approval is None:
                approval = tpl.get("approval_template")
        try:
            task = wb.submit(title, description, team_id, approval_template=approval,
                             workspace_id=body.get("workspace_id") or "default")
        except ValueError as exc:
            raise ApiError(str(exc), 400) from exc
        return {"ok": True, "task": wb.task_detail(task["id"])}

    def approve(req: Request) -> dict:
        res = wb.approve(req.params["task_id"], req.body.get("opinion") or "")
        out = _done(wb, res)
        out["budget_blocked"] = bool(res.get("budget_blocked"))
        return out

    def reject(req: Request) -> dict:
        return _done(wb, wb.reject(
            req.params["task_id"],
            req.body.get("target") or "",
            req.body.get("opinion") or "",
        ))

    def supplement(req: Request) -> dict:
        return _done(wb, wb.supplement(req.params["task_id"], req.body.get("opinion") or ""))

    def intervene(req: Request) -> dict:
        return _done(wb, wb.intervene(req.params["task_id"], req.body.get("action") or ""))

    def cancel(req: Request) -> dict:
        return _done(wb, wb.cancel(req.params["task_id"], req.body.get("opinion") or ""))

    def resume(req: Request) -> dict:
        detail = wb.resume_task(req.params["task_id"])
        return {"ok": True, "task": detail}

    def add_subtask(req: Request) -> dict:
        detail = wb.add_subtask(req.params["task_id"], req.body or {})
        return {"ok": True, "task": detail}

    def update_subtask(req: Request) -> dict:
        detail = wb.update_subtask(req.params["task_id"], req.params["subtask_id"], req.body or {})
        return {"ok": True, "task": detail}

    def delete_subtask(req: Request) -> dict:
        detail = wb.delete_subtask(req.params["task_id"], req.params["subtask_id"])
        return {"ok": True, "task": detail}

    def retry_subtask(req: Request) -> dict:
        detail = wb.retry_subtask(req.params["task_id"], req.params["subtask_id"])
        return {"ok": True, "task": detail}

    def report_markdown(req: Request) -> FileResponse:
        task_id = req.params["task_id"]
        text = wb.report_markdown(task_id)
        name = f"report-{task_id}.md"
        return FileResponse(name, text.encode("utf-8"), "text/markdown; charset=utf-8", filename_star=name)

    def delivery_bundle(req: Request) -> FileResponse:
        task_id = req.params["task_id"]
        filename, data = wb.export_delivery(task_id)
        return FileResponse(filename, data, "application/zip", filename_star=filename)

    def unknown_action(req: Request) -> None:
        raise ApiError("未知操作", 404)

    def list_knowledge(req: Request) -> dict:
        task_id = req.params["task_id"]
        _require_task(wb, task_id)
        return {"ok": True, "items": wb.list_knowledge(task_id)}

    def add_knowledge(req: Request) -> dict:
        body = req.body or {}
        task_id = req.params["task_id"]
        _require_task(wb, task_id)
        path = (body.get("path") or "").strip()
        if not path:
            raise ApiError("缺少文件路径 path")
        item = wb.add_knowledge(task_id, path, body.get("name") or None)
        return {"ok": True, "item": item, "items": wb.list_knowledge(task_id)}

    def delete_knowledge(req: Request) -> dict:
        task_id = req.params["task_id"]
        _require_task(wb, task_id)
        wb.delete_knowledge(task_id, req.params["item_id"])
        return {"ok": True, "items": wb.list_knowledge(task_id)}

    router.get("/api/tasks", list_tasks)
    router.get("/api/tasks/{task_id}", get_task)
    router.post("/api/tasks", create_task)
    router.post("/api/tasks/{task_id}/approve", approve)
    router.post("/api/tasks/{task_id}/reject", reject)
    router.post("/api/tasks/{task_id}/supplement", supplement)
    router.post("/api/tasks/{task_id}/intervene", intervene)
    router.post("/api/tasks/{task_id}/cancel", cancel)
    router.post("/api/tasks/{task_id}/resume", resume)
    router.get("/api/tasks/{task_id}/report.md", report_markdown)
    router.get("/api/tasks/{task_id}/delivery", delivery_bundle)
    router.post("/api/tasks/{task_id}/subtasks", add_subtask)
    router.patch("/api/tasks/{task_id}/subtasks/{subtask_id}", update_subtask)
    router.delete("/api/tasks/{task_id}/subtasks/{subtask_id}", delete_subtask)
    router.post("/api/tasks/{task_id}/subtasks/{subtask_id}/retry", retry_subtask)
    router.get("/api/tasks/{task_id}/knowledge", list_knowledge)
    router.post("/api/tasks/{task_id}/knowledge", add_knowledge)
    router.delete("/api/tasks/{task_id}/knowledge/{item_id}", delete_knowledge)
    # 兜底：/api/tasks/<id>/<未知动作> 给出明确提示（必须最后注册）
    router.post("/api/tasks/{task_id}/{action}", unknown_action)

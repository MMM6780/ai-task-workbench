"""任务接口：看板列表、任务详情、提交需求、四关审批动作。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/tasks | - | 任务列表，?limit=100 |
| GET  | /api/tasks/{task_id} | - | 任务详情（含子任务、审批记录、执行日志、报告） |
| POST | /api/tasks | {title, description, team_id?} | 提交需求 |
| POST | /api/tasks/{task_id}/approve | {opinion?} | 审批通过（G1~G4 通用） |
| POST | /api/tasks/{task_id}/reject | {target, opinion?} | 驳回到指定节点 |
| POST | /api/tasks/{task_id}/supplement | {opinion} | 补充信息重做本关前置 |
| POST | /api/tasks/{task_id}/intervene | {action: pause\\|resume} | 暂停 / 恢复 |
| POST | /api/tasks/{task_id}/cancel | {opinion?} | 取消任务 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import ApiError, Request, Router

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
        return {"ok": True, "tasks": wb.list_tasks(int(req.query.get("limit", 100)))}

    def get_task(req: Request) -> dict:
        return {"ok": True, "task": _require_task(wb, req.params["task_id"])}

    def create_task(req: Request) -> dict:
        task = wb.submit(
            req.body.get("title") or "",
            req.body.get("description") or "",
            req.body.get("team_id") or None,
        )
        return {"ok": True, "task": wb.task_detail(task["id"])}

    def approve(req: Request) -> dict:
        return _done(wb, wb.approve(req.params["task_id"], req.body.get("opinion") or ""))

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

    def unknown_action(req: Request) -> None:
        raise ApiError("未知操作", 404)

    router.get("/api/tasks", list_tasks)
    router.get("/api/tasks/{task_id}", get_task)
    router.post("/api/tasks", create_task)
    router.post("/api/tasks/{task_id}/approve", approve)
    router.post("/api/tasks/{task_id}/reject", reject)
    router.post("/api/tasks/{task_id}/supplement", supplement)
    router.post("/api/tasks/{task_id}/intervene", intervene)
    router.post("/api/tasks/{task_id}/cancel", cancel)
    # 兜底：/api/tasks/<id>/<未知动作> 给出明确提示（必须最后注册）
    router.post("/api/tasks/{task_id}/{action}", unknown_action)

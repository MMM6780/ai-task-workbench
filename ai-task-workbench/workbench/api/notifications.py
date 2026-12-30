"""通知接口：AI 完成环节 / 需要审批 / 出现问题 时给界面主动弹窗。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/notifications | - | 通知列表，?after_id=0&unread=0&limit=50 → {notifications, unread, latest_id} |
| POST | /api/notifications/ack | {ids?: [1,2], all?: false} | 把通知标记为已读 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import Request, Router

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    def list_notifications(req: Request) -> dict:
        after_id = int(req.query.get("after_id", 0) or 0)
        limit = int(req.query.get("limit", 50) or 50)
        unread_only = str(req.query.get("unread", "0")).lower() in ("1", "true", "yes")
        return {
            "ok": True,
            "notifications": wb.notifier.list(after_id=after_id, unread_only=unread_only, limit=limit),
            "unread": wb.notifier.unread_count(),
            "latest_id": wb.notifier.latest_id(),
        }

    def ack_notifications(req: Request) -> dict:
        all_ = bool(req.body.get("all"))
        ids = req.body.get("ids") or []
        if not isinstance(ids, list):
            ids = []
        acked = wb.notifier.ack(ids=ids, all_=all_)
        return {"ok": True, "acked": acked, "unread": wb.notifier.unread_count()}

    router.get("/api/notifications", list_notifications)
    router.post("/api/notifications/ack", ack_notifications)

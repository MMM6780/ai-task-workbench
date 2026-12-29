"""用量与费用接口：按 任务 / 提供方 / 密钥 / 天 汇总，并支持导出 CSV。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/usage?group_by=task&start=&end=&task_id= | 用量与费用汇总 |
| GET | /api/usage/export?group_by=task&start=&end=&task_id= | 导出 CSV（带 UTF-8 BOM） |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import FileResponse, Request, Router
from ..services import usage as U

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    def _summary(req: Request) -> dict:
        return U.usage_summary(
            wb.db,
            group_by=req.query.get("group_by") or "task",
            start=req.query.get("start") or None,
            end=req.query.get("end") or None,
            task_id=req.query.get("task_id") or None,
        )

    def get_usage(req: Request) -> dict:
        return {"ok": True, **_summary(req)}

    def export_usage(req: Request) -> FileResponse:
        summary = _summary(req)
        text = U.usage_csv(summary)
        name = f"usage-{summary['group_by']}.csv"
        return FileResponse(name, text.encode("utf-8-sig"), "text/csv; charset=utf-8", filename_star=name)

    router.get("/api/usage", get_usage)
    router.get("/api/usage/export", export_usage)

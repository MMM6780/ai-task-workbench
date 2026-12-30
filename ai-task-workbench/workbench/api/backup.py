"""备份与恢复接口。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/backup/export | - | 导出备份 zip（数据库快照，剔除 api_keys） |
| POST | /api/backup/import | application/zip 原始字节 | 校验并恢复备份；恢复前自动另存当前库为安全副本 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import ApiError, FileResponse, Request, Router
from ..services import audit, backup

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    def export(req: Request) -> FileResponse:
        filename, content = backup.export_backup(wb.db)
        return FileResponse(filename=filename, content=content, content_type="application/zip")

    def import_(req: Request) -> dict:
        raw = req.body.get("__raw__")
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            raise ApiError("请上传备份 zip 文件（Content-Type: application/zip）")
        try:
            result = backup.import_backup(wb.db, wb.config.data_dir, bytes(raw))
        except backup.BackupError as exc:
            raise ApiError(str(exc)) from exc
        audit.log(wb.db, "boss", "restore_backup", "backup", None,
                  {"meta": result.get("meta"), "safety_backup": result.get("safety_backup")})
        return result

    router.get("/api/backup/export", export)
    router.post("/api/backup/import", import_)

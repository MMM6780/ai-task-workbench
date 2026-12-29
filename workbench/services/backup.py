"""备份与恢复：导出 zip（数据库快照 + 元信息，剔除 api_keys）与导入恢复。

约定：
- 备份包包含 ``workbench.db``（一致的 SQLite 快照，已清空 api_keys 表）与 ``meta.json``；
- 密钥（api_keys）与主密钥（master.key）不随备份迁移，恢复后需要重新录入密钥；
- 导入前先校验备份包（zip 结构、格式版本、SQLite 完整性、必要数据表、结构版本不高于当前程序），
  校验通过后把当前库另存为 ``<data_dir>/backups/pre-restore-<时间>.db`` 作为安全副本，
  再用备份库覆盖当前库并执行迁移到最新结构版本。
"""
from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..db.database import Database, latest_schema_version
from ..util import now_iso

BACKUP_FORMAT = 1
BACKUP_DB_NAME = "workbench.db"
BACKUP_META_NAME = "meta.json"
REQUIRED_TABLES = {"tasks", "settings", "providers", "approvals", "audit_log"}


class BackupError(ValueError):
    """备份/恢复的业务错误（消息直接展示给用户）。"""


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _snapshot(db: Database, dest: Path) -> None:
    """把当前数据库一致地复制到 dest，并在副本里剔除 api_keys。"""
    src = sqlite3.connect(str(db.path))
    try:
        out = sqlite3.connect(str(dest))
        try:
            src.backup(out)
            out.execute("DELETE FROM api_keys")
            out.commit()
        finally:
            out.close()
    finally:
        src.close()


def export_backup(db: Database) -> tuple[str, bytes]:
    """导出备份，返回 (建议文件名, zip 字节)。"""
    with tempfile.TemporaryDirectory(prefix="wb_backup_") as tmp:
        snap = Path(tmp) / BACKUP_DB_NAME
        _snapshot(db, snap)
        meta = {
            "format": BACKUP_FORMAT,
            "app_version": __version__,
            "schema_version": db.schema_version(),
            "exported_at": now_iso(),
            "note": "api_keys 已剔除，密钥不随备份迁移",
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(snap, BACKUP_DB_NAME)
            zf.writestr(BACKUP_META_NAME, json.dumps(meta, ensure_ascii=False, indent=2))
    return f"workbench-backup-{_timestamp()}.zip", buf.getvalue()


def _read_backup(zip_bytes: bytes) -> tuple[dict, bytes]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise BackupError("备份文件不是有效的 zip 包") from exc
    with zf:
        names = set(zf.namelist())
        if BACKUP_DB_NAME not in names or BACKUP_META_NAME not in names:
            raise BackupError("备份包缺少 workbench.db 或 meta.json")
        try:
            meta = json.loads(zf.read(BACKUP_META_NAME).decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise BackupError("备份包 meta.json 无法解析") from exc
        if not isinstance(meta, dict) or meta.get("format") != BACKUP_FORMAT:
            raise BackupError("备份格式不受支持")
        return meta, zf.read(BACKUP_DB_NAME)


def import_backup(db: Database, data_dir: str | Path, zip_bytes: bytes) -> dict:
    """校验并恢复备份，返回 {meta, safety_backup, schema_version}。"""
    meta, db_bytes = _read_backup(zip_bytes)
    with tempfile.TemporaryDirectory(prefix="wb_restore_") as tmp:
        tmpdb = Path(tmp) / BACKUP_DB_NAME
        tmpdb.write_bytes(db_bytes)
        conn = sqlite3.connect(str(tmpdb))
        try:
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            except sqlite3.DatabaseError as exc:
                raise BackupError("备份数据库无法读取") from exc
            if integrity != "ok":
                raise BackupError("备份数据库完整性检查失败")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            missing = sorted(REQUIRED_TABLES - tables)
            if missing:
                raise BackupError(f"备份数据库缺少必要数据表：{', '.join(missing)}")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            latest = latest_schema_version()
            if version > latest:
                raise BackupError(f"备份来自更新版本的程序（结构版本 {version}），当前程序最高支持 {latest}")
        finally:
            conn.close()

        backup_dir = Path(data_dir) / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        safety = backup_dir / f"pre-restore-{_timestamp()}.db"
        src = sqlite3.connect(str(db.path))
        try:
            dst = sqlite3.connect(str(safety))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()

        src = sqlite3.connect(str(tmpdb))
        try:
            dst = sqlite3.connect(str(db.path))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()

    # 覆盖完成后迁移到最新结构版本
    db.init_schema()
    return {
        "ok": True,
        "meta": meta,
        "safety_backup": str(safety),
        "schema_version": db.schema_version(),
    }

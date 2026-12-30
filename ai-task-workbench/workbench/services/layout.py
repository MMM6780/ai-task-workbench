"""数据目录布局（v2）：目录骨架、旧版平铺结构迁移、默认工作区。

布局（``<data_dir>`` 下）::

    config/      layout.json（布局版本与迁移记录）、ui-state.json
    data/        workbench.db、master.key、migrations/（随包迁移脚本副本）
    secrets/     预留：独立的凭据文件
    workspaces/<id>/  workspace.json、memory/、attachments/、plans/、tasks/、outputs/
    teams/ skills/ plugins/ artifacts/ backups/ cache/ logs/ runtime/ app-window/

迁移规则（参照《目录架构与界面规划》§5）：
- 启动时读 ``config/layout.json`` 的 ``layout_version``；缺失或低于 2 视为旧版平铺布局；
- 若旧文件（``workbench.db`` / ``master.key`` / ``port.txt``）存在，先打包到
  ``backups/pre-v0.2-<时间>.zip`` 作为迁移前备份；
- 然后把 ``workbench.db``、``master.key`` 移入 ``data/``，``port.txt`` 移入 ``runtime/``；
- 迁移失败回滚已移动的文件并抛出异常；成功后最后写 ``layout.json``。
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

from ..config import AppConfig, resource_path

LAYOUT_VERSION = 2
DEFAULT_WORKSPACE_ID = "default"
DEFAULT_WORKSPACE_NAME = "默认工作区"
_WS_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
_LEGACY_FILES = ("workbench.db", "master.key", "port.txt")


def layout_info(config: AppConfig) -> dict | None:
    """读取 ``config/layout.json``；不存在或损坏返回 None。"""
    p = Path(config.layout_path)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return data if isinstance(data, dict) else None


def is_legacy_layout(config: AppConfig) -> bool:
    """是否存在旧版平铺文件且尚未写过布局标记。"""
    root = Path(config.data_dir)
    info = layout_info(config)
    if info and int(info.get("layout_version") or 0) >= LAYOUT_VERSION:
        return False
    return any((root / n).exists() for n in _LEGACY_FILES)


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _ensure_tree(config: AppConfig) -> None:
    config.ensure_dirs()
    for sub in ("cache", "data", "marketplaces"):
        (config.plugins_dir / sub).mkdir(parents=True, exist_ok=True)


def _sync_migrations(config: AppConfig, source: Path | None = None) -> int:
    """把随包迁移脚本复制到 ``data/migrations/``（不覆盖已存在文件），返回复制数量。"""
    src = Path(source) if source else resource_path("workbench", "db", "migrations")
    dest = config.migrations_dir
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    if not src.is_dir():
        return 0
    for f in sorted(src.glob("*.sql")):
        target = dest / f.name
        if not target.exists():
            shutil.copy2(f, target)
            copied += 1
    return copied


def workspace_dir(config: AppConfig, workspace_id: str) -> Path:
    """工作区目录；非法 id 直接拒绝，避免路径穿越。"""
    if not _WS_ID_RE.match(workspace_id or ""):
        raise ValueError("工作区 id 只能包含字母、数字、下划线和连字符（1~40 位）")
    return config.workspaces_dir / workspace_id


def ensure_workspace(config: AppConfig, workspace_id: str, name: str = "",
                     description: str = "") -> Path:
    """创建（或补全）一个工作区文件夹与 workspace.json。"""
    wdir = workspace_dir(config, workspace_id)
    for sub in ("memory", "attachments", "plans", "tasks", "outputs"):
        (wdir / sub).mkdir(parents=True, exist_ok=True)
    meta = wdir / "workspace.json"
    if not meta.exists():
        payload = {
            "id": workspace_id,
            "name": name or (DEFAULT_WORKSPACE_NAME if workspace_id == DEFAULT_WORKSPACE_ID else workspace_id),
            "description": description,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        meta.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return wdir


def migrate_layout(config: AppConfig, migrations_source: Path | None = None) -> dict:
    """确保 v2 布局就绪；旧版平铺数据自动备份并迁移。返回迁移结果摘要。"""
    root = Path(config.data_dir)
    root.mkdir(parents=True, exist_ok=True)
    info = layout_info(config)
    if info and int(info.get("layout_version") or 0) >= LAYOUT_VERSION:
        _ensure_tree(config)
        _seed_default_workspace(config)
        return {"migrated": False, "layout_version": LAYOUT_VERSION}

    legacy = is_legacy_layout(config)
    backup_name = ""
    backup_zip: Path | None = None
    if legacy:
        config.backups_dir.mkdir(parents=True, exist_ok=True)
        backup_zip = config.backups_dir / f"pre-v0.2-{_timestamp()}.zip"
        with zipfile.ZipFile(backup_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in _LEGACY_FILES:
                src = root / name
                if src.exists():
                    zf.write(src, name)
        backup_name = backup_zip.name

    moved: list[tuple[Path, Path]] = []
    try:
        _ensure_tree(config)
        if legacy:
            moves = (
                (root / "workbench.db", config.db_path),
                (root / "master.key", config.vault_key_path),
                (root / "port.txt", config.port_file),
            )
            for src, dst in moves:
                if src.exists() and not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
                    moved.append((dst, src))
        _sync_migrations(config, migrations_source)
        _seed_default_workspace(config)
        config.layout_path.write_text(
            json.dumps({
                "layout_version": LAYOUT_VERSION,
                "migrated_at": datetime.now().isoformat(timespec="seconds"),
                "migrated_from_legacy": bool(legacy),
                "pre_migration_backup": backup_name,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        # 回滚已移动的文件，保证旧数据不被拆散
        for dst, src in reversed(moved):
            try:
                if dst.exists() and not src.exists():
                    shutil.move(str(dst), str(src))
            except Exception:  # noqa: BLE001
                pass
        if backup_zip and backup_zip.exists():
            try:
                backup_zip.unlink()
            except Exception:  # noqa: BLE001
                pass
        raise
    return {"migrated": bool(legacy), "layout_version": LAYOUT_VERSION, "backup": backup_name}


def _seed_default_workspace(config: AppConfig) -> None:
    ensure_workspace(config, DEFAULT_WORKSPACE_ID, DEFAULT_WORKSPACE_NAME, "默认工作区")


def list_workspaces(config: AppConfig) -> list[dict]:
    """列出 ``workspaces/`` 下的工作区（以 workspace.json 为准，缺元数据时按目录名补齐）。"""
    base = Path(config.workspaces_dir)
    base.mkdir(parents=True, exist_ok=True)
    out: list[dict] = []
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        meta_file = d / "workspace.json"
        data: dict = {}
        if meta_file.exists():
            try:
                raw = json.loads(meta_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
            except Exception:  # noqa: BLE001
                data = {}
        out.append({
            "id": d.name,
            "name": data.get("name") or d.name,
            "description": data.get("description") or "",
            "created_at": data.get("created_at") or "",
            "path": str(d),
        })
    out.sort(key=lambda w: (w["id"] != DEFAULT_WORKSPACE_ID, w["name"]))
    return out

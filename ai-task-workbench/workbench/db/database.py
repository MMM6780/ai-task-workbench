"""SQLite 访问层：每次操作独立连接，事务用 BEGIN IMMEDIATE，WAL 模式。

结构版本与迁移：
- ``PRAGMA user_version`` 记录结构版本（新建库由 schema.sql 直接写为最新版本）；
- 旧库启动时按版本号顺序执行 ``migrations/00N_*.sql``，每个迁移在独立事务内完成，
  失败整体回滚并保留原版本号；迁移前自动把数据库备份为 ``workbench.db.bak-v{旧版本}``。
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..config import resource_path

SCHEMA_PATH = resource_path("workbench", "db", "schema.sql")
MIGRATIONS_DIR = resource_path("workbench", "db", "migrations")
_MIGRATION_RE = re.compile(r"^(\d+)_.*\.sql$")


def available_migrations() -> list[tuple[int, Path]]:
    """按版本号升序列出迁移脚本 ``[(版本号, 路径), ...]``。"""
    base = Path(MIGRATIONS_DIR)
    if not base.is_dir():
        return []
    found: list[tuple[int, Path]] = []
    for path in base.iterdir():
        m = _MIGRATION_RE.match(path.name)
        if m and path.is_file():
            found.append((int(m.group(1)), path))
    found.sort(key=lambda item: item[0])
    return found


def latest_schema_version() -> int:
    """代码支持的最新结构版本号（无迁移脚本时为 0）。"""
    items = available_migrations()
    return items[-1][0] if items else 0


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    # ---------- 连接 ----------
    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """写事务（BEGIN IMMEDIATE），异常自动回滚。"""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    # ---------- 初始化 ----------
    def init_schema(self) -> None:
        """建库或升级到最新结构版本。"""
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            has_tasks = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tasks'"
            ).fetchone()
            if has_tasks is None:
                # 全新数据库：直接执行最新 schema（文件内已写 PRAGMA user_version）
                conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            self._migrate(conn)
        finally:
            conn.close()
        self._initialized = True

    def schema_version(self) -> int:
        """当前数据库的结构版本号。"""
        with self.read() as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])

    def _backup_before_migrate(self, conn: sqlite3.Connection, current: int) -> Path | None:
        """迁移前用 SQLite 在线备份 API 备份，返回备份路径。"""
        if not self.path.exists() or self.path.stat().st_size == 0:
            return None
        target = self.path.with_name(f"{self.path.name}.bak-v{current}")
        try:
            dest = sqlite3.connect(str(target))
            try:
                conn.backup(dest)
            finally:
                dest.close()
            return target
        except sqlite3.Error:
            return None

    def _migrate(self, conn: sqlite3.Connection) -> None:
        """执行所有未应用的迁移；单个迁移失败时回滚并抛出。"""
        current = int(conn.execute("PRAGMA user_version").fetchone()[0])
        pending = [(version, path) for version, path in available_migrations() if version > current]
        if not pending:
            return
        self._backup_before_migrate(conn, current)
        for version, path in pending:
            sql = path.read_text(encoding="utf-8")
            script = (
                "BEGIN IMMEDIATE;\n"
                + sql
                + f"\nPRAGMA user_version = {int(version)};\nCOMMIT;"
            )
            try:
                conn.executescript(script)
            except sqlite3.Error:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    # ---------- 便捷读写 ----------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self.tx() as conn:
            cur = conn.execute(sql, tuple(params))
            return cur.lastrowid

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self.read() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [dict(r) for r in rows]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        with self.read() as conn:
            row = conn.execute(sql, tuple(params)).fetchone()
            return dict(row) if row else None

    def setting_get(self, key: str, default: Any = None, conn: sqlite3.Connection | None = None) -> Any:
        import json

        sql = "SELECT value_json FROM settings WHERE key = ?"
        if conn is not None:
            row = conn.execute(sql, (key,)).fetchone()
        else:
            row = self.query_one(sql, (key,))
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except ValueError:
            return default

    def setting_set(self, key: str, value: Any, conn: sqlite3.Connection | None = None) -> None:
        from ..util import dumps, now_iso

        now = now_iso()
        sql = (
            "INSERT INTO settings(key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at"
        )
        params = (key, dumps(value), now)
        if conn is not None:
            conn.execute(sql, params)
        else:
            self.execute(sql, params)

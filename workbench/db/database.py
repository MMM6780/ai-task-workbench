"""SQLite 访问层：每次操作独立连接，事务用 BEGIN IMMEDIATE，WAL 模式。"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..config import resource_path

SCHEMA_PATH = resource_path("workbench", "db", "schema.sql")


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
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        finally:
            conn.close()
        self._initialized = True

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

"""主动通知中心：AI 完成一个环节 / 需要审批 / 出现问题 时写入通知并触发弹窗。

通知分三类（kind）：
- ``approval``  到达审批关，向用户发出「请审批 / 请确认」的请求（action=approve）
- ``completed`` 任务全部完成、交付报告已生成（action=view）
- ``error``     某个环节执行失败、任务受阻，需要用户处理（action=fix）

写入后调用已注册的 sink（服务器把它接到桌面弹窗；测试里可以注入回调）。
同一条未读通知（task_id + kind + title + message 相同）不会重复写入。
"""
from __future__ import annotations

import threading
from typing import Callable

from ..db import Database
from ..util import now_iso

#: 通知类型常量
KIND_APPROVAL = "approval"
KIND_COMPLETED = "completed"
KIND_ERROR = "error"
KIND_TIMEOUT = "timeout"

KIND_LABELS = {
    KIND_APPROVAL: "需要你处理",
    KIND_COMPLETED: "环节完成",
    KIND_ERROR: "出现问题",
    KIND_TIMEOUT: "审批超时",
}

Sink = Callable[[dict], None]


class Notifier:
    """通知的读写与广播。线程安全：引擎可能在后台线程里 push。"""

    def __init__(self, db: Database):
        self.db = db
        self._sinks: list[Sink] = []
        self._lock = threading.Lock()

    # ---------- sink（弹窗回调） ----------
    def add_sink(self, sink: Sink) -> None:
        """注册弹窗回调（重复注册同一个回调会被忽略）。"""
        with self._lock:
            if sink not in self._sinks:
                self._sinks.append(sink)

    def remove_sink(self, sink: Sink) -> None:
        with self._lock:
            if sink in self._sinks:
                self._sinks.remove(sink)

    # ---------- 写入 ----------
    def push(self, task_id: str | None, kind: str, title: str, message: str = "",
             action: str = "view") -> dict | None:
        """写入一条通知并广播给 sink；相同内容的未读通知直接复用（不重复弹窗）。"""
        title = (title or "").strip() or "AI 任务工作台"
        message = (message or "").strip()
        with self._lock:
            existing = self.db.query_one(
                "SELECT * FROM notifications WHERE task_id IS ? AND kind = ? AND title = ? "
                "AND message = ? AND read_at IS NULL ORDER BY id DESC LIMIT 1",
                (task_id, kind, title, message),
            )
            if existing:
                return existing
            note_id = self.db.execute(
                "INSERT INTO notifications (ts, task_id, kind, title, message, action, read_at) "
                "VALUES (?, ?, ?, ?, ?, ?, NULL)",
                (now_iso(), task_id, kind, title, message, action),
            )
            row = self.db.query_one("SELECT * FROM notifications WHERE id = ?", (note_id,))
        for sink in list(self._sinks):
            try:
                sink(dict(row))
            except Exception:
                pass
        return row

    # ---------- 查询 ----------
    def list(self, after_id: int = 0, unread_only: bool = False, limit: int = 50) -> list[dict]:
        """按 id 升序返回通知；after_id 用于轮询「上次之后的新通知」。"""
        sql = "SELECT * FROM notifications WHERE id > ?"
        params: list = [int(after_id or 0)]
        if unread_only:
            sql += " AND read_at IS NULL"
        sql += " ORDER BY id ASC LIMIT ?"
        params.append(max(1, min(int(limit or 50), 200)))
        return self.db.query(sql, params)

    def unread_count(self) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM notifications WHERE read_at IS NULL") or {"n": 0}
        return int(row["n"])

    def latest_id(self) -> int:
        row = self.db.query_one("SELECT COALESCE(MAX(id), 0) AS m FROM notifications") or {"m": 0}
        return int(row["m"])

    # ---------- 确认已读 ----------
    def ack(self, ids: list[int] | None = None, all_: bool = False) -> int:
        """把指定通知（或全部）标记为已读，返回本次确认的条数。"""
        now = now_iso()
        with self.db.tx() as conn:
            if all_:
                cur = conn.execute("UPDATE notifications SET read_at = ? WHERE read_at IS NULL", (now,))
                return int(cur.rowcount or 0)
            clean = [int(i) for i in (ids or []) if str(i).lstrip("-").isdigit()]
            if not clean:
                return 0
            marks = ", ".join("?" for _ in clean)
            cur = conn.execute(
                f"UPDATE notifications SET read_at = ? WHERE read_at IS NULL AND id IN ({marks})",
                [now, *clean],
            )
            return int(cur.rowcount or 0)

"""Key 池：轮询 + 权重 + 失败冷却。

- acquire：挑一个可用 Key（active 且冷却已过），优先总调用次数少的，其次权重高的 → 轮询效果。
- on_success：清零失败计数，累计调用次数与 token。
- on_failure：失败计数 +1；连续失败达阈值（默认 3）进入冷却，冷却期默认 5 分钟。
"""
from __future__ import annotations

import datetime as dt

from ..db import Database
from ..util import now_iso

FAIL_THRESHOLD = 3
COOLDOWN_MINUTES = 5


def _parse(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts)
    except ValueError:
        return None


def _is_cooling(row: dict, now: dt.datetime | None = None) -> bool:
    until = _parse(row.get("cooldown_until"))
    if not until:
        return False
    now = now or dt.datetime.now().astimezone()
    return until > now


def acquire(db: Database, provider_id: int) -> dict | None:
    rows = db.query(
        "SELECT * FROM api_keys WHERE provider_id = ? AND status IN ('active', 'cooling') ORDER BY total_requests ASC, weight DESC, id ASC",
        (provider_id,),
    )
    now = dt.datetime.now().astimezone()
    for row in rows:
        if row["status"] == "cooling" and _is_cooling(row, now):
            continue
        # 冷却到期：恢复 active
        if row["status"] == "cooling":
            db.execute("UPDATE api_keys SET status = 'active', fail_count = 0, cooldown_until = NULL WHERE id = ?", (row["id"],))
            row["status"] = "active"
        return row
    return None


def on_success(db: Database, key_id: int, tokens: int = 0) -> None:
    db.execute(
        """UPDATE api_keys SET status = 'active', fail_count = 0, cooldown_until = NULL,
           total_requests = total_requests + 1, total_tokens = total_tokens + ?, last_used_at = ?
           WHERE id = ?""",
        (int(tokens or 0), now_iso(), key_id),
    )


def on_failure(db: Database, key_id: int) -> None:
    row = db.query_one("SELECT fail_count FROM api_keys WHERE id = ?", (key_id,))
    fails = int(row["fail_count"]) + 1 if row else 1
    if fails >= FAIL_THRESHOLD:
        until = (dt.datetime.now().astimezone() + dt.timedelta(minutes=COOLDOWN_MINUTES)).isoformat(timespec="seconds")
        db.execute(
            "UPDATE api_keys SET fail_count = ?, status = 'cooling', cooldown_until = ?, total_requests = total_requests + 1, last_used_at = ? WHERE id = ?",
            (fails, until, now_iso(), key_id),
        )
    else:
        db.execute(
            "UPDATE api_keys SET fail_count = ?, total_requests = total_requests + 1, last_used_at = ? WHERE id = ?",
            (fails, now_iso(), key_id),
        )

"""审计日志：追加式写入。表上有触发器禁止 UPDATE / DELETE。"""
from __future__ import annotations

import json

from ..db import Database
from ..util import now_iso


def log(db: Database, actor: str, action: str, entity_type: str, entity_id: str | None = None, detail: dict | None = None) -> None:
    db.execute(
        "INSERT INTO audit_log (ts, actor, action, entity_type, entity_id, detail_json) VALUES (?, ?, ?, ?, ?, ?)",
        (now_iso(), actor, action, entity_type, entity_id, json.dumps(detail or {}, ensure_ascii=False)),
    )


def list_recent(db: Database, limit: int = 200) -> list[dict]:
    return db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (int(limit),))

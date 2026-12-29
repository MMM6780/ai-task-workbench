"""通用小工具：时间、ID、JSON。"""
from __future__ import annotations

import datetime as _dt
import json
import uuid
from typing import Any


def now_iso() -> str:
    """本地时区的 ISO8601 时间字符串（精确到秒）。"""
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(text: str | None, default: Any = None) -> Any:
    if text is None or text == "":
        return default
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default


def mask_secret(secret: str) -> str:
    """只显示尾 4 位，用于界面脱敏展示。"""
    if not secret:
        return ""
    tail = secret[-4:] if len(secret) > 4 else secret
    return f"****{tail}"


def truncate(text: str, limit: int = 300) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"

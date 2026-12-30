"""版本检查（Phase 4）：可配置更新地址，离线/失败时安静降级，不影响主流程。

更新地址返回 JSON（``{"version": "1.0.1", "notes": "...", "url": "..."}``）或纯文本版本号即可。
"""
from __future__ import annotations

import json
import re
import urllib.request

_VER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _VER_RE.search(str(text or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def check_update(current: str, url: str, timeout: float = 3.0) -> dict:
    """返回 {current, latest, has_update, notes?, url?, error?}，不抛异常。"""
    result: dict = {"current": current, "latest": None, "has_update": False}
    url = (url or "").strip()
    if not url:
        result["note"] = "未配置更新检查地址"
        return result
    if not url.lower().startswith(("http://", "https://")):
        result["error"] = "更新检查地址必须是 http(s) 链接"
        return result
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json, text/plain"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(64 * 1024).decode("utf-8", errors="replace").strip()
    except Exception as exc:  # 网络不可用、超时、404 等均降级为提示
        result["error"] = f"检查更新失败：{type(exc).__name__}"
        return result
    latest = None
    notes = ""
    page = ""
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            latest = str(data.get("version") or data.get("latest") or "").strip() or None
            notes = str(data.get("notes") or "")
            page = str(data.get("url") or "")
    except ValueError:
        latest = raw.splitlines()[0].strip() if raw else None
    cur_v = parse_version(current)
    new_v = parse_version(latest or "")
    result["latest"] = latest
    if cur_v and new_v:
        result["has_update"] = new_v > cur_v
    if notes:
        result["notes"] = notes
    if page:
        result["url"] = page
    return result

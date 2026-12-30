"""访问口令与登录会话（Phase 4 · 可选安全门槛）。

设计边界：
- 默认关闭（``settings.security.enabled = false``），与历史「仅本机 127.0.0.1 免鉴权」行为一致；
- 启用后，除 ``/api/health``、``/api/auth/*`` 外的全部 ``/api/*`` 请求必须携带有效令牌
  （请求头 ``X-Auth-Token``、查询参数 ``token`` 或 Cookie ``wb_token``）；
- 口令使用 PBKDF2-HMAC-SHA256（16 字节随机盐 + 200000 轮）哈希后存库，不保存明文；
- 令牌为 32 字节随机串，仅保存在内存，12 小时过期，服务重启即失效；
- 单用户 PIN 登录映射为 boss 角色（users 表的三角色保留给后续多用户场景）。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from ..db import Database
from . import audit

SETTING_KEY = "security"
PBKDF2_ROUNDS = 200_000
SESSION_TTL_SEC = 12 * 3600
PUBLIC_PATHS = ("/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout")

_lock = threading.RLock()
_sessions: dict[str, dict] = {}


def _cfg(db: Database) -> dict:
    data = db.setting_get(SETTING_KEY, {}) or {}
    return data if isinstance(data, dict) else {}


def is_enabled(db: Database) -> bool:
    return bool(_cfg(db).get("enabled"))


def _hash_pin(pin: str, salt: bytes, rounds: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, int(rounds)).hex()


def set_pin(db: Database, pin: str, operator: str = "boss") -> dict:
    """设置（或修改）访问口令并启用访问门槛。"""
    pin = str(pin or "").strip()
    if len(pin) < 4 or len(pin) > 32:
        raise ValueError("访问口令长度需在 4~32 位之间")
    salt = secrets.token_bytes(16)
    cfg = {"enabled": True, "salt": salt.hex(), "rounds": PBKDF2_ROUNDS,
           "hash": _hash_pin(pin, salt, PBKDF2_ROUNDS)}
    db.setting_set(SETTING_KEY, cfg)
    audit.log(db, operator, "set_access_pin", "settings", SETTING_KEY, {})
    return {"enabled": True}


def disable_pin(db: Database, current_pin: str, operator: str = "boss") -> dict:
    """关闭访问门槛（需提供当前口令）。"""
    if not verify_pin(db, current_pin):
        raise ValueError("当前口令不正确")
    cfg = _cfg(db)
    cfg["enabled"] = False
    cfg.pop("hash", None)
    cfg.pop("salt", None)
    db.setting_set(SETTING_KEY, cfg)
    with _lock:
        _sessions.clear()
    audit.log(db, operator, "disable_access_pin", "settings", SETTING_KEY, {})
    return {"enabled": False}


def verify_pin(db: Database, pin: str) -> bool:
    cfg = _cfg(db)
    if not cfg.get("enabled") or not cfg.get("hash") or not cfg.get("salt"):
        return False
    try:
        salt = bytes.fromhex(cfg["salt"])
    except ValueError:
        return False
    rounds = int(cfg.get("rounds") or PBKDF2_ROUNDS)
    return hmac.compare_digest(_hash_pin(str(pin or "").strip(), salt, rounds), cfg["hash"])


def issue_token() -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _lock:
        _prune(now)
        _sessions[token] = {"created": now, "last": now}
    return token


def _prune(now: float) -> None:
    expired = [t for t, s in _sessions.items() if now - s["last"] > SESSION_TTL_SEC]
    for t in expired:
        _sessions.pop(t, None)


def token_valid(token: str | None) -> bool:
    if not token:
        return False
    now = time.time()
    with _lock:
        _prune(now)
        sess = _sessions.get(token)
        if not sess:
            return False
        sess["last"] = now
        return True


def revoke_token(token: str | None) -> None:
    if not token:
        return
    with _lock:
        _sessions.pop(token, None)


def revoke_all() -> None:
    with _lock:
        _sessions.clear()


def login(db: Database, pin: str, actor: str = "boss") -> str | None:
    """口令正确返回新令牌，否则返回 None 并记一条失败审计。"""
    if not verify_pin(db, pin):
        audit.log(db, actor, "login_failed", "auth", None, {})
        return None
    token = issue_token()
    audit.log(db, actor, "login", "auth", None, {})
    return token


def request_allowed(db: Database, path: str, token: str | None) -> bool:
    """服务端鉴权判断：未启用口令时一律放行；公开路径放行；其余需有效令牌。"""
    if not is_enabled(db):
        return True
    if path in PUBLIC_PATHS or path.startswith("/api/auth/"):
        return True
    return token_valid(token)

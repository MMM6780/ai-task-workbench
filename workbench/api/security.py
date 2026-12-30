"""安全与版本接口（Phase 4 · v1.0）。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/auth/status | - | 是否启用访问口令、当前请求是否已登录 |
| POST | /api/auth/login | {pin} | 口令登录：返回令牌并写入 HttpOnly Cookie |
| POST | /api/auth/logout | - | 退出登录（吊销当前令牌并清 Cookie） |
| POST | /api/settings/security | {pin} 或 {current_pin, pin} 或 {action: "disable", current_pin} | 启用 / 修改 / 关闭访问口令 |
| POST | /api/security/rotate-master | - | 轮换主密钥并用新密钥重新加密全部 API 密钥 |
| GET  | /api/version/check | - | 按配置的更新地址检查新版本 |
| POST | /api/settings/update | {url} | 保存更新检查地址 |
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .http import ApiError, Request, Router
from .. import __version__
from ..services import audit, security, version_check

if TYPE_CHECKING:
    from ..services.engine import Workbench


def _token_of(req: Request) -> str:
    tok = (req.headers.get("x-auth-token") or req.headers.get("X-Auth-Token") or "").strip()
    if tok:
        return tok
    cookie = req.headers.get("cookie") or ""
    for part in cookie.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "wb_token":
            return value.strip()
    return str(req.body.get("token") or req.query.get("token") or "").strip()


def register(router: Router, wb: "Workbench") -> None:
    def auth_status(req: Request) -> dict:
        enabled = security.is_enabled(wb.db)
        token = _token_of(req)
        return {"ok": True, "enabled": enabled, "authenticated": (not enabled) or security.token_valid(token),
                "role": "boss" if enabled and security.token_valid(token) else ("boss" if not enabled else None)}

    def auth_login(req: Request) -> dict:
        if not security.is_enabled(wb.db):
            return {"ok": True, "enabled": False, "authenticated": True}
        pin = str(req.body.get("pin") or "")
        token = security.login(wb.db, pin)
        if not token:
            raise ApiError("访问口令不正确", 401)
        return {"ok": True, "enabled": True, "authenticated": True, "token": token, "role": "boss"}

    def auth_logout(req: Request) -> dict:
        security.revoke_token(_token_of(req))
        return {"ok": True}

    def save_security(req: Request) -> dict:
        body = req.body or {}
        action = str(body.get("action") or "").strip().lower()
        if action == "disable":
            security.disable_pin(wb.db, str(body.get("current_pin") or ""))
            return {"ok": True, "enabled": False}
        pin = str(body.get("pin") or "").strip()
        if not pin:
            raise ValueError("请填写新的访问口令（4~32 位）")
        if security.is_enabled(wb.db):
            if not security.verify_pin(wb.db, str(body.get("current_pin") or "")):
                raise ValueError("当前口令不正确")
        security.set_pin(wb.db, pin)
        security.revoke_all()
        token = security.issue_token()
        return {"ok": True, "enabled": True, "token": token}

    def rotate_master(req: Request) -> dict:
        result = wb.rotate_master_key()
        return {"ok": True, **result}

    def version_check_handler(req: Request) -> dict:
        cfg = wb.db.setting_get("update", {}) or {}
        url = str(cfg.get("url") or "")
        return {"ok": True, **version_check.check_update(__version__, url)}

    def save_update(req: Request) -> dict:
        url = str(req.body.get("url") or "").strip()
        if url and not url.lower().startswith(("http://", "https://")):
            raise ValueError("更新检查地址必须是 http(s) 链接，留空表示关闭")
        wb.db.setting_set("update", {"url": url})
        audit.log(wb.db, "boss", "update_settings", "settings", "update", {"url": url})
        return {"ok": True, "update": {"url": url}}

    router.get("/api/auth/status", auth_status)
    router.post("/api/auth/login", auth_login)
    router.post("/api/auth/logout", auth_logout)
    router.post("/api/settings/security", save_security)
    router.post("/api/security/rotate-master", rotate_master)
    router.get("/api/version/check", version_check_handler)
    router.post("/api/settings/update", save_update)

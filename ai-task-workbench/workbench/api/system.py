"""系统接口：健康检查、设置、审计、统计与退出。

| 方法 | 路径 | 请求体 | 说明 |
|---|---|---|---|
| GET  | /api/health | - | 服务健康检查 {ok, version} |
| GET  | /api/settings | - | 审批模板、预算单价、执行策略、阶段标签 |
| POST | /api/settings/approval-template | {gates: {关卡: {enabled?, timeout_minutes?, timeout_action?}}} | 保存审批模板 |
| POST | /api/settings/pricing | {est_tokens_in?, est_tokens_out?, price_in_per_1k?, price_out_per_1k?, budget_limit_per_task?} | 保存预算估算参数 |
| POST | /api/settings/execution | {concurrency?, max_attempts?, max_calls_per_task?} | 保存执行策略（并发度 / 重试上限 / 总调用上限） |
| GET  | /api/env/eda | ?refresh=1 | EDA 环境探测（CLI 版本 / daemon / 连接器 / 宿主兼容性 / 修复指引） |
| POST | /api/settings/eda | {executable} | 保存 easyeda 可执行文件路径并立即重新探测 |
| GET  | /api/audit | - | 最近审计日志，?limit=200 |
| GET  | /api/stats | - | 任务与调用统计 |
| POST | /api/shutdown | - | 关闭本地服务 |
| POST | /api/ui/presence | {focused?, visible?} | 界面上报是否正被用户看着（决定用页面弹窗还是系统弹窗） |
"""
from __future__ import annotations

import csv
import io
import threading
from typing import TYPE_CHECKING, Callable

from .http import FileResponse, Request, Router
from .. import __version__, desktop
from ..domain import stages as S
from ..services import audit, security

if TYPE_CHECKING:
    from ..services.engine import Workbench

VERSION = __version__

#: 预算估算字段类型：int 为 token 估算量，float 为单价
_PRICING_INT_FIELDS = ("est_tokens_in", "est_tokens_out")
_PRICING_FLOAT_FIELDS = ("price_in_per_1k", "price_out_per_1k", "budget_limit_per_task")
_TIMEOUT_ACTIONS = ("wait", "remind")


def register(router: Router, wb: "Workbench", on_shutdown: Callable[[], None] | None = None) -> None:
    """把系统相关路由挂到路由表。on_shutdown 由 server 注入（关闭 HTTP 服务）。"""

    def health(req: Request) -> dict:
        return {"ok": True, "version": VERSION}

    def get_settings(req: Request) -> dict:
        return {
            "ok": True,
            "approval_template": wb.approval_template(),
            "pricing": wb.db.setting_get("pricing", {}),
            "execution": wb.get_execution_policy(),
            "eda": wb.eda_settings(),
            "security": {"enabled": security.is_enabled(wb.db)},
            "update": wb.db.setting_get("update", {"url": ""}),
            "version": VERSION,
            "stages": S.STAGE_LABELS,
        }

    def save_approval_template(req: Request) -> dict:
        tmpl = wb.approval_template()
        gates = tmpl.setdefault("gates", {})
        for stage_key, cfg in (req.body.get("gates") or {}).items():
            if stage_key not in gates or not isinstance(cfg, dict):
                continue
            if "enabled" in cfg:
                gates[stage_key]["enabled"] = bool(cfg["enabled"])
            if "timeout_minutes" in cfg:
                gates[stage_key]["timeout_minutes"] = int(cfg["timeout_minutes"] or 0)
            if "timeout_action" in cfg:
                action = str(cfg["timeout_action"] or "wait").strip()
                if action not in _TIMEOUT_ACTIONS:
                    raise ValueError(f"超时动作只能是：{' / '.join(_TIMEOUT_ACTIONS)}")
                gates[stage_key]["timeout_action"] = action
        wb.db.setting_set("approval_template", tmpl)
        audit.log(wb.db, "boss", "update_approval_template", "settings", "approval_template", req.body)
        return {"ok": True, "approval_template": tmpl}

    def save_pricing(req: Request) -> dict:
        pricing = wb.db.setting_get("pricing", {}) or {}
        for field in _PRICING_INT_FIELDS:
            if field in req.body:
                pricing[field] = int(req.body[field])
        for field in _PRICING_FLOAT_FIELDS:
            if field in req.body:
                value = float(req.body[field] or 0)
                if value < 0:
                    raise ValueError(f"{field} 不能为负数")
                pricing[field] = value
        wb.db.setting_set("pricing", pricing)
        return {"ok": True, "pricing": pricing}

    def save_execution(req: Request) -> dict:
        saved = wb.set_execution_policy(req.body or {})
        return {"ok": True, "execution": saved}

    def get_eda_env(req: Request) -> dict:
        refresh = str(req.query.get("refresh") or "").strip().lower() in ("1", "true", "yes")
        return {"ok": True, "eda": wb.get_eda_env(refresh=refresh)}

    def save_eda(req: Request) -> dict:
        env = wb.set_eda_settings(req.body or {})
        return {"ok": True, "eda": env, "settings": wb.eda_settings()}

    def list_audit(req: Request) -> dict:
        return {"ok": True, "audit": audit.list_recent(wb.db, int(req.query.get("limit", 200)))}

    def export_audit(req: Request) -> FileResponse:
        rows = audit.list_recent(wb.db, 100000)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "ts", "actor", "action", "entity_type", "entity_id", "detail_json"])
        for r in reversed(rows):
            writer.writerow([r.get("id"), r.get("ts"), r.get("actor"), r.get("action"),
                             r.get("entity_type"), r.get("entity_id") or "", r.get("detail_json") or ""])
        data = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return FileResponse(filename="audit-log.csv", content=data, content_type="text/csv; charset=utf-8")

    def stats(req: Request) -> dict:
        return {"ok": True, "stats": wb.stats()}

    def shutdown(req: Request) -> dict:
        # 先返回响应，再由独立线程关闭服务，避免请求线程被 shutdown 阻塞
        if on_shutdown is not None:
            threading.Timer(0.1, on_shutdown).start()
        return {"ok": True, "message": "正在退出"}

    def report_presence(req: Request) -> dict:
        desktop.PRESENCE.mark(bool(req.body.get("focused")), bool(req.body.get("visible")))
        return {"ok": True}

    router.get("/api/health", health)
    router.get("/api/settings", get_settings)
    router.post("/api/settings/approval-template", save_approval_template)
    router.post("/api/settings/pricing", save_pricing)
    router.post("/api/settings/execution", save_execution)
    router.get("/api/env/eda", get_eda_env)
    router.post("/api/settings/eda", save_eda)
    router.get("/api/audit", list_audit)
    router.get("/api/audit/export", export_audit)
    router.get("/api/stats", stats)
    router.post("/api/shutdown", shutdown)
    router.post("/api/ui/presence", report_presence)

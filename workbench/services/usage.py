"""用量与费用：单价解析、单次调用费用计算、按维度汇总与 CSV 导出。

价格口径（单位：元 / 千 token）：
- 提供方 config_json 中显式配置了 ``price_in_per_1k`` / ``price_out_per_1k`` 时，优先用提供方单价；
- 否则回落到设置里的全局单价（settings.pricing）。
预估 token 数同理：提供方 config_json 的 ``est_tokens_in`` / ``est_tokens_out`` 优先。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from ..domain.templates import DEFAULT_PRICING
from ..util import loads

GROUP_BY_VALUES = ("task", "provider", "key", "day")
CURRENCY = "元"


def global_pricing(db) -> dict:
    """全局预算参数（补齐默认值）。"""
    raw = db.setting_get("pricing", None)
    if isinstance(raw, str):
        raw = loads(raw, {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    merged = dict(DEFAULT_PRICING)
    for k, v in raw.items():
        if v is not None:
            merged[k] = v
    merged.setdefault("budget_limit_per_task", 0.0)
    return merged


def provider_pricing(provider: dict | None, global_p: dict) -> tuple[float, float]:
    """返回 (输入单价, 输出单价)，单位元/千 token。"""
    if provider:
        cfg = loads(provider.get("config_json"), {}) or {}
        if "price_in_per_1k" in cfg or "price_out_per_1k" in cfg:
            return float(cfg.get("price_in_per_1k") or 0.0), float(cfg.get("price_out_per_1k") or 0.0)
    return float(global_p.get("price_in_per_1k") or 0.0), float(global_p.get("price_out_per_1k") or 0.0)


def provider_estimates(provider: dict | None, global_p: dict) -> tuple[int, int]:
    """返回单次调用的预估 (输入 tokens, 输出 tokens)。"""
    cfg = loads(provider.get("config_json"), {}) or {} if provider else {}
    est_in = int(cfg.get("est_tokens_in") or global_p.get("est_tokens_in") or 1200)
    est_out = int(cfg.get("est_tokens_out") or global_p.get("est_tokens_out") or 800)
    return est_in, est_out


def calc_cost(tokens_in: int | float, tokens_out: int | float, price_in: float, price_out: float) -> float:
    """按 token 数与单价计算费用（元，保留 6 位小数）。"""
    cost = float(tokens_in or 0) / 1000.0 * float(price_in or 0.0) + float(tokens_out or 0) / 1000.0 * float(price_out or 0.0)
    return round(cost, 6)


def first_provider_for(db, capability: str) -> dict | None:
    """某能力当前排在最前的启用提供方（与 Registry 的挑选顺序一致）。"""
    return db.query_one(
        "SELECT * FROM providers WHERE capability = ? AND enabled = 1 ORDER BY sort_order ASC, id ASC LIMIT 1",
        (capability,),
    )


def task_usage(db, task_id: str) -> dict:
    """单个任务的实际用量与费用汇总。"""
    row = db.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout, "
        "COALESCE(SUM(cost),0) AS cost FROM executions WHERE task_id = ?",
        (task_id,),
    ) or {"n": 0, "tin": 0, "tout": 0, "cost": 0}
    return {
        "attempts": int(row["n"]),
        "tokens_in": int(row["tin"]),
        "tokens_out": int(row["tout"]),
        "cost": round(float(row["cost"] or 0.0), 6),
        "currency": CURRENCY,
    }


def usage_summary(db, group_by: str = "task", start: str | None = None, end: str | None = None,
                  task_id: str | None = None) -> dict:
    """按 任务 / 提供方 / 密钥 / 天 汇总 executions。"""
    group_by = (group_by or "task").strip().lower()
    if group_by not in GROUP_BY_VALUES:
        raise ValueError(f"group_by 只能是 {' / '.join(GROUP_BY_VALUES)}")
    if group_by == "task":
        key_expr, label_expr = "e.task_id", "COALESCE(t.title, e.task_id)"
    elif group_by == "provider":
        key_expr, label_expr = "COALESCE(e.provider_id, 0)", "COALESCE(e.provider_name, '未知提供方')"
    elif group_by == "key":
        key_expr = "COALESCE(e.api_key_id, 0)"
        label_expr = "CASE WHEN k.id IS NULL THEN '未关联密钥' ELSE k.label || ' (' || k.hint || ')' END"
    else:
        key_expr = "substr(e.started_at, 1, 10)"
        label_expr = "substr(e.started_at, 1, 10)"

    where = ["1 = 1"]
    params: list[Any] = []
    if start:
        where.append("e.started_at >= ?")
        params.append(start if len(start) > 10 else start + "T00:00:00")
    if end:
        where.append("e.started_at <= ?")
        params.append(end if len(end) > 10 else end + "T23:59:59")
    if task_id:
        where.append("e.task_id = ?")
        params.append(task_id)

    sql = f"""
        SELECT {key_expr} AS key, {label_expr} AS label,
               COUNT(*) AS attempts,
               COALESCE(SUM(CASE WHEN e.status = 'success' THEN 1 ELSE 0 END), 0) AS successes,
               COALESCE(SUM(CASE WHEN e.status = 'success' THEN 0 ELSE 1 END), 0) AS failures,
               COALESCE(SUM(e.tokens_in), 0) AS tokens_in,
               COALESCE(SUM(e.tokens_out), 0) AS tokens_out,
               COALESCE(SUM(e.cost), 0) AS cost
        FROM executions e
        LEFT JOIN tasks t ON t.id = e.task_id
        LEFT JOIN api_keys k ON k.id = e.api_key_id
        WHERE {' AND '.join(where)}
        GROUP BY {key_expr}
        ORDER BY cost DESC, attempts DESC, key ASC
    """
    items = []
    for r in db.query(sql, params):
        items.append({
            "key": r["key"],
            "label": r["label"],
            "attempts": int(r["attempts"]),
            "successes": int(r["successes"]),
            "failures": int(r["failures"]),
            "tokens_in": int(r["tokens_in"]),
            "tokens_out": int(r["tokens_out"]),
            "cost": round(float(r["cost"] or 0.0), 6),
        })
    totals = {
        "attempts": sum(i["attempts"] for i in items),
        "successes": sum(i["successes"] for i in items),
        "failures": sum(i["failures"] for i in items),
        "tokens_in": sum(i["tokens_in"] for i in items),
        "tokens_out": sum(i["tokens_out"] for i in items),
        "cost": round(sum(i["cost"] for i in items), 6),
    }
    return {"group_by": group_by, "items": items, "totals": totals, "currency": CURRENCY}


def usage_csv(summary: dict) -> str:
    """把汇总结果转成 CSV 文本（不含 BOM；调用方按需加 BOM 方便 Excel 打开）。"""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["分组", "名称", "调用次数", "成功", "失败", "输入 tokens", "输出 tokens", "费用（元）"])
    for i in summary.get("items") or []:
        writer.writerow([i["key"], i["label"], i["attempts"], i["successes"], i["failures"],
                         i["tokens_in"], i["tokens_out"], i["cost"]])
    t = summary.get("totals") or {}
    writer.writerow(["合计", "", t.get("attempts", 0), t.get("successes", 0), t.get("failures", 0),
                     t.get("tokens_in", 0), t.get("tokens_out", 0), t.get("cost", 0)])
    return buf.getvalue()

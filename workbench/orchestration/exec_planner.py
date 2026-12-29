"""执行计划与预算：把子任务列表换算成“要调什么能力、预计花多少”。

预算按设置的 pricing 估算（元/千 token）；EDA 等本地工具能力不计费。
"""
from __future__ import annotations

from ..domain.templates import DEFAULT_PRICING
from ..util import loads

CAPABILITY_LABELS = {
    "text": "文本",
    "image": "图像",
    "video": "视频",
    "search": "搜索",
    "eda": "EDA 设计",
}


def build_exec_plan(db, subtasks: list[dict]) -> dict:
    pricing = loads(db.setting_get("pricing", None), None) or dict(DEFAULT_PRICING)
    est_in = int(pricing.get("est_tokens_in", 1200))
    est_out = int(pricing.get("est_tokens_out", 800))
    price_in = float(pricing.get("price_in_per_1k", 0.0))
    price_out = float(pricing.get("price_out_per_1k", 0.0))

    items = []
    total_cost = 0.0
    by_capability: dict[str, int] = {}
    for idx, st in enumerate(subtasks):
        cap = st.get("capability") or "text"
        by_capability[cap] = by_capability.get(cap, 0) + 1
        if cap == "eda":
            tokens_in = tokens_out = 0
            cost = 0.0
            note = "本地工具能力，不消耗外部 Key；需要时由流程给出具体动作参数与回读校验"
        else:
            tokens_in, tokens_out = est_in, est_out
            cost = round(tokens_in / 1000 * price_in + tokens_out / 1000 * price_out, 4)
            note = "按预估 token 估算"
        total_cost += cost
        items.append({
            "index": idx,
            "title": st.get("title"),
            "capability": cap,
            "capability_label": CAPABILITY_LABELS.get(cap, cap),
            "role": st.get("role"),
            "est_tokens_in": tokens_in,
            "est_tokens_out": tokens_out,
            "est_cost": cost,
            "note": note,
        })
    return {
        "items": items,
        "by_capability": by_capability,
        "total_est_tokens": sum(i["est_tokens_in"] + i["est_tokens_out"] for i in items),
        "total_est_cost": round(total_cost, 4),
        "currency": "元",
        "pricing": pricing,
        "max_attempts": 3,
        "note": "预算为估算值；实际消耗以执行日志 executions 记录为准",
    }

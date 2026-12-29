"""默认审批模板与配置项。"""
from __future__ import annotations

DEFAULT_APPROVAL_TEMPLATE: dict = {
    "gates": {
        "g1_submit_confirm": {
            "enabled": True,
            "timeout_minutes": 0,       # 0 = 不启用超时
            "timeout_action": "wait",   # wait / auto_approve / auto_reject（预留）
        },
        "g2_plan_approval": {
            "enabled": True,
            "timeout_minutes": 0,
            "timeout_action": "wait",
        },
        "g3_exec_confirm": {
            "enabled": True,
            "timeout_minutes": 0,
            "timeout_action": "wait",
        },
        "g4_result_acceptance": {
            "enabled": True,
            "timeout_minutes": 0,
            "timeout_action": "wait",
        },
    }
}

# 默认估算假设（执行前预算用；单位：token；可经设置覆盖）
DEFAULT_PRICING: dict = {
    "est_tokens_in": 1200,
    "est_tokens_out": 800,
    "price_in_per_1k": 0.0,    # 元 / 千输入 token（默认内置引擎不产生费用）
    "price_out_per_1k": 0.0,   # 元 / 千输出 token
}

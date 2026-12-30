"""执行调度策略：并发度、单子任务重试上限、单任务总调用上限。

取值优先级：
1. settings 里的 ``execution``（界面「审批与设置 → 执行调度」保存的值）；
2. ``AppConfig`` 的默认值（exe 出厂值）；
3. 本模块兜底值。

所有值都会做范围收敛，避免把并发或重试调到不可控的范围把本机打满。
"""
from __future__ import annotations

DEFAULTS = {
    "concurrency": 2,          # 无依赖子任务并发数（1 = 完全串行）
    "max_attempts": 3,         # 单个子任务最多尝试次数（含首次）
    "max_calls_per_task": 40,  # 单个任务总调用次数上限（含重试/降级），0 = 不限
}

RANGES = {
    "concurrency": (1, 8),
    "max_attempts": (1, 10),
    "max_calls_per_task": (0, 500),
}


def _clamp(key: str, value) -> int:
    lo, hi = RANGES[key]
    try:
        v = int(value)
    except (TypeError, ValueError):
        v = DEFAULTS[key]
    return max(lo, min(hi, v))


def execution_policy(db, config=None) -> dict:
    """返回生效的执行调度策略（已合并设置覆盖与配置默认值）。"""
    policy = {
        "concurrency": int(getattr(config, "execution_concurrency", DEFAULTS["concurrency"])),
        "max_attempts": int(getattr(config, "max_attempts", DEFAULTS["max_attempts"])),
    }
    cap = getattr(config, "max_calls_per_task", None)
    policy["max_calls_per_task"] = DEFAULTS["max_calls_per_task"] if cap is None else int(cap)

    raw = db.setting_get("execution", None) if db is not None else None
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                policy[key] = raw[key]
    for key in DEFAULTS:
        policy[key] = _clamp(key, policy[key])
    return policy


def save_execution_policy(db, data: dict) -> dict:
    """校验并保存界面提交的执行策略（只覆盖提交了的字段）。"""
    current = execution_policy(db)
    for key in DEFAULTS:
        if key not in data:
            continue
        raw = data[key]
        if raw is None or raw == "":
            raw = DEFAULTS[key]
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必须是整数")
        lo, hi = RANGES[key]
        if value < lo or value > hi:
            raise ValueError(f"{key} 取值范围 {lo}~{hi}")
        current[key] = value
    db.setting_set("execution", dict(current))
    return current

"""能力适配器统一接口。

任务只绑定“能力”（text / image / video / search / eda），不绑定厂商；
每个厂商实现为一个适配器，由 Registry 按 providers 表顺序挑选、失败降级。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class AdapterRequest:
    capability: str
    prompt: str
    system: str = ""
    meta: dict = field(default_factory=dict)
    max_tokens: int = 2048
    timeout: float | None = None          # None 时由 Registry 用 config.execution_timeout_sec 填充
    cancel_check: Callable[[], bool] | None = None  # 返回 True 表示任务已被取消，尽快中止


@dataclass
class AdapterResult:
    ok: bool
    text: str = ""
    error: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    evidence: dict | None = None  # 原始证据（EDA 回读校验 / 工具输出 JSON），由 Registry 落库


class Adapter:
    adapter_type = "base"
    needs_key = False

    def __init__(self, provider: dict):
        self.provider = provider

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:  # noqa: ARG002
        raise NotImplementedError

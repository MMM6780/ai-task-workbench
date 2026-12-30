"""能力注册表：按能力挑适配器、管 Key 池轮换与失败降级，并把每次调用写入 executions。"""
from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..db import Database
from ..services import keypool, usage
from ..util import dumps, now_iso, truncate
from .base import Adapter, AdapterRequest, AdapterResult
from .builtin import BuiltinAdapter
from .eda import EDAAdapter
from .llm import LLMAdapter

_SECRET_LEAK_FIELDS = ("api_key", "secret", "token")


class Registry:
    def __init__(self, db: Database, config, vault, eda_env=None):
        self.db = db
        self.config = config
        self.vault = vault
        self.eda_env = eda_env

    def _build(self, provider: dict) -> Adapter | None:
        kind = provider.get("adapter")
        if kind == "builtin":
            return BuiltinAdapter(provider)
        if kind == "llm":
            return LLMAdapter(provider)
        if kind == "eda":
            return EDAAdapter(provider, self.config.eda_executable, self.eda_env)
        return None

    def run(self, capability: str, request: AdapterRequest, task_id: str, subtask_id: str | None = None, attempt: int = 1) -> AdapterResult:
        if request.cancel_check and request.cancel_check():
            return AdapterResult(False, error="任务已取消")
        timeout = request.timeout if request.timeout else self.config.execution_timeout_sec
        request = replace(request, timeout=float(timeout))
        providers = self.db.query(
            "SELECT * FROM providers WHERE capability = ? AND enabled = 1 ORDER BY sort_order ASC, id ASC",
            (capability,),
        )
        if not providers:
            return AdapterResult(False, error=f"没有可用于「{capability}」的能力提供方，请先在设置中添加")
        errors: list[str] = []
        last_evidence = None
        for provider in providers:
            if request.cancel_check and request.cancel_check():
                return AdapterResult(False, error="任务已取消")
            adapter = self._build(provider)
            if adapter is None:
                errors.append(f"{provider['name']}：未知适配器 {provider['adapter']}")
                continue
            ok_avail, why = adapter.available()
            if not ok_avail:
                errors.append(f"{provider['name']}：{why}")
                continue
            key_row = None
            secret = None
            if adapter.needs_key:
                key_row = keypool.acquire(self.db, provider["id"])
                if key_row is None:
                    errors.append(f"{provider['name']}：无可用密钥（未配置或全部冷却中）")
                    continue
                try:
                    secret = self.vault.decrypt(key_row["ciphertext"])
                except Exception as exc:
                    errors.append(f"{provider['name']}：密钥解密失败（{exc}）")
                    continue
            started = time.time()
            try:
                result = adapter.run(request, secret)
            except Exception as exc:  # 适配器内部异常不应打断整条流水线
                result = AdapterResult(False, error=f"{type(exc).__name__}：{exc}")
            finally:
                secret = None
            latency_ms = int((time.time() - started) * 1000)
            self._log_execution(task_id, subtask_id, provider, key_row, attempt, result, latency_ms, request)
            if result.ok:
                if key_row is not None:
                    keypool.on_success(self.db, key_row["id"], result.tokens_in + result.tokens_out)
                return result
            if key_row is not None:
                keypool.on_failure(self.db, key_row["id"])
            if result.evidence:
                last_evidence = result.evidence
            errors.append(f"{provider['name']}：{result.error or '调用失败'}")
            if provider is not providers[-1]:
                errors.append("[已切换下一提供方]")
        return AdapterResult(False, error="；".join(errors), evidence=last_evidence)

    def _log_execution(self, task_id, subtask_id, provider, key_row, attempt, result, latency_ms, request) -> None:
        try:
            global_p = usage.global_pricing(self.db)
            price_in, price_out = usage.provider_pricing(provider, global_p)
            cost = usage.calc_cost(result.tokens_in, result.tokens_out, price_in, price_out)
            evidence = getattr(result, "evidence", None)
            evidence_json = None
            if evidence:
                try:
                    evidence_json = truncate(dumps(evidence), 60000)
                except Exception:
                    evidence_json = None
            self.db.execute(
                """INSERT INTO executions
                   (task_id, subtask_id, capability, provider_id, provider_name, api_key_id, attempt, status,
                    latency_ms, tokens_in, tokens_out, cost, currency, request_summary, result_summary, evidence_json,
                    error, started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id, subtask_id, provider.get("capability"), provider.get("id"), provider.get("name"),
                    key_row["id"] if key_row else None, attempt, "success" if result.ok else "failed",
                    latency_ms, int(result.tokens_in or 0), int(result.tokens_out or 0),
                    cost, usage.CURRENCY,
                    truncate(request.prompt, 300),
                    truncate(result.text, 300) if result.ok else "",
                    evidence_json,
                    None if result.ok else truncate(result.error, 500),
                    now_iso(), now_iso(),
                ),
            )
        except Exception:
            # 执行日志失败不阻断业务返回
            pass


def add_provider(db: Database, name: str, capability: str, adapter: str, base_url: str | None = None,
                 model: str | None = None, config: dict | None = None, needs_key: bool = False,
                 sort_order: int = 100) -> int:
    import json

    return db.execute(
        """INSERT INTO providers (name, capability, adapter, base_url, model, config_json, needs_key, enabled, sort_order, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
        (name, capability, adapter, base_url, model, json.dumps(config or {}, ensure_ascii=False),
         1 if needs_key else 0, sort_order, now_iso()),
    )

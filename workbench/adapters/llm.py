"""OpenAI 兼容协议的大模型适配器（只依赖标准库 urllib）。

参考书童的模型配置字段：provider / protocol / baseUrl / apiKey / modelName / maxTokens。
这里只实现 openai 兼容协议；其余协议显式报“暂不支持”，不假装可用。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..util import loads
from .base import Adapter, AdapterRequest, AdapterResult


class LLMAdapter(Adapter):
    adapter_type = "llm"
    needs_key = True

    def available(self) -> tuple[bool, str]:
        base = (self.provider.get("base_url") or "").strip()
        model = (self.provider.get("model") or "").strip()
        cfg = loads(self.provider.get("config_json"), {}) or {}
        protocol = cfg.get("protocol", "openai")
        if not base or not model:
            return False, "缺少接口地址或模型名"
        if protocol != "openai":
            return False, f"暂只支持 openai 兼容协议（当前配置：{protocol}）"
        return True, ""

    def _endpoint(self) -> str:
        base = self.provider["base_url"].strip().rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1") or base.endswith("/v4"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:
        ok, why = self.available()
        if not ok:
            return AdapterResult(False, error=why)
        payload = {
            "model": self.provider["model"],
            "messages": [
                {"role": "system", "content": req.system or "你是 AI 任务工作台里的执行角色，只输出要求的内容。"},
                {"role": "user", "content": req.prompt},
            ],
            "temperature": 0.2,
            "max_tokens": int(req.max_tokens or 2048),
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(self._endpoint(), data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=req.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            return AdapterResult(False, error=f"HTTP {exc.code}：{detail or exc.reason}")
        except urllib.error.URLError as exc:
            return AdapterResult(False, error=f"网络不可达：{exc.reason}")
        except Exception as exc:
            return AdapterResult(False, error=f"{type(exc).__name__}：{exc}")

        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            return AdapterResult(False, error=f"响应格式不符合 OpenAI 兼容协议：{str(data)[:200]}")
        usage = data.get("usage") or {}
        return AdapterResult(
            True,
            text=text,
            tokens_in=int(usage.get("prompt_tokens") or 0),
            tokens_out=int(usage.get("completion_tokens") or 0),
        )

"""大模型适配器（只依赖标准库 urllib）：OpenAI 兼容 / Anthropic Messages / Gemini / OpenAI Responses。

provider.config_json 里可配置：
- ``protocol``：openai（默认）/ anthropic / gemini / openai_responses
- ``reasoning_effort``：low / medium / high（openai 与 openai_responses 生效）
- ``thinking_budget``：思考预算 token 数（anthropic / gemini 生效）
- ``stream``：true 时使用 SSE 流式返回并聚合增量（默认 false）
- ``price_in_per_1k`` / ``price_out_per_1k`` / ``est_tokens_in`` / ``est_tokens_out``：本提供方单价与预估
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request

from ..util import loads
from .base import Adapter, AdapterRequest, AdapterResult

_DEFAULT_SYSTEM = "你是 AI 任务工作台里的执行角色，只输出要求的内容。"
PROTOCOLS = ("openai", "anthropic", "gemini", "openai_responses")


class _Cancelled(Exception):
    """调用方在流式读取过程中取消了任务。"""


class LLMAdapter(Adapter):
    adapter_type = "llm"
    needs_key = True

    # ---------- 配置与可用性 ----------
    def _cfg(self) -> dict:
        return loads(self.provider.get("config_json"), {}) or {}

    def available(self) -> tuple[bool, str]:
        base = (self.provider.get("base_url") or "").strip()
        model = (self.provider.get("model") or "").strip()
        cfg = self._cfg()
        protocol = cfg.get("protocol", "openai")
        if not base or not model:
            return False, "缺少接口地址或模型名"
        if protocol not in PROTOCOLS:
            return False, f"暂不支持协议 {protocol}（支持：{' / '.join(PROTOCOLS)}）"
        return True, ""

    # ---------- 端点 ----------
    def _endpoint_openai(self) -> str:
        base = self.provider["base_url"].strip().rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1") or base.endswith("/v4"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    def _endpoint_anthropic(self) -> str:
        base = self.provider["base_url"].strip().rstrip("/")
        if base.endswith("/messages"):
            return base
        if base.endswith("/v1"):
            return base + "/messages"
        return base + "/v1/messages"

    def _endpoint_gemini(self, stream: bool) -> str:
        base = self.provider["base_url"].strip().rstrip("/")
        model = self.provider["model"].strip()
        if model.startswith("models/"):
            model = model[len("models/"):]
        if ":generateContent" in base or ":streamGenerateContent" in base:
            url = base
        elif base.endswith("/v1beta") or base.endswith("/v1"):
            url = f"{base}/models/{model}:generateContent"
        else:
            url = f"{base}/v1beta/models/{model}:generateContent"
        if stream:
            url = url.replace(":generateContent", ":streamGenerateContent")
            if "alt=sse" not in url:
                url += ("&" if "?" in url else "?") + "alt=sse"
        return url

    def _endpoint_responses(self) -> str:
        base = self.provider["base_url"].strip().rstrip("/")
        if base.endswith("/responses"):
            return base
        if base.endswith("/v1"):
            return base + "/responses"
        return base + "/v1/responses"

    # ---------- HTTP 与 SSE ----------
    def _post(self, url: str, headers: dict, payload: dict, timeout: float):
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        return urllib.request.urlopen(request, timeout=timeout)

    def _sse(self, resp, req: AdapterRequest):
        """逐行读取 SSE，产出 data: 后面的 JSON 对象；期间检查取消标记。"""
        for raw in resp:
            if req.cancel_check and req.cancel_check():
                raise _Cancelled()
            line = raw.decode("utf-8", errors="replace").strip()
            if not line or line.startswith(":") or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                if data == "[DONE]":
                    break
                continue
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if isinstance(obj, dict):
                yield obj

    # ---------- 统一入口 ----------
    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:
        ok, why = self.available()
        if not ok:
            return AdapterResult(False, error=why)
        if req.cancel_check and req.cancel_check():
            return AdapterResult(False, error="任务已取消")
        cfg = self._cfg()
        protocol = cfg.get("protocol", "openai")
        handler = {
            "openai": self._run_openai,
            "anthropic": self._run_anthropic,
            "gemini": self._run_gemini,
            "openai_responses": self._run_responses,
        }[protocol]
        timeout = float(req.timeout or 60)
        try:
            return handler(req, api_key, cfg, timeout)
        except _Cancelled:
            return AdapterResult(False, error="任务已取消")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            return AdapterResult(False, error=f"HTTP {exc.code}：{detail or exc.reason}")
        except urllib.error.URLError as exc:
            if isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout)):
                return AdapterResult(False, error=f"请求超时（{timeout:g}s）")
            return AdapterResult(False, error=f"网络不可达：{exc.reason}")
        except (TimeoutError, socket.timeout) as exc:
            return AdapterResult(False, error=f"请求超时（{timeout:g}s）：{exc}")
        except Exception as exc:
            return AdapterResult(False, error=f"{type(exc).__name__}：{exc}")

    # ---------- OpenAI Chat Completions ----------
    def _run_openai(self, req: AdapterRequest, api_key: str | None, cfg: dict, timeout: float) -> AdapterResult:
        system_text = req.system or _DEFAULT_SYSTEM
        payload = {
            "model": self.provider["model"],
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": req.prompt},
            ],
            "temperature": 0.2,
            "max_tokens": int(req.max_tokens or 2048),
        }
        effort = str(cfg.get("reasoning_effort") or "").strip()
        if effort:
            payload["reasoning_effort"] = effort
        stream = bool(cfg.get("stream"))
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        url = self._endpoint_openai()
        with self._post(url, headers, payload, timeout) as resp:
            if not stream:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                try:
                    text = data["choices"][0]["message"]["content"] or ""
                except (KeyError, IndexError, TypeError):
                    return AdapterResult(False, error=f"响应格式不符合 OpenAI 兼容协议：{str(data)[:200]}")
                usage = data.get("usage") or {}
                return AdapterResult(True, text=text, tokens_in=int(usage.get("prompt_tokens") or 0),
                                     tokens_out=int(usage.get("completion_tokens") or 0))
            parts: list[str] = []
            usage: dict = {}
            got = False
            for obj in self._sse(resp, req):
                got = True
                for ch in obj.get("choices") or []:
                    delta = (ch or {}).get("delta") or {}
                    c = delta.get("content")
                    if isinstance(c, str) and c:
                        parts.append(c)
                u = obj.get("usage")
                if u:
                    usage = u
            if not got:
                return AdapterResult(False, error="流式响应为空或格式不符合 OpenAI 兼容协议")
            return AdapterResult(True, text="".join(parts), tokens_in=int(usage.get("prompt_tokens") or 0),
                                 tokens_out=int(usage.get("completion_tokens") or 0))

    # ---------- Anthropic Messages ----------
    def _run_anthropic(self, req: AdapterRequest, api_key: str | None, cfg: dict, timeout: float) -> AdapterResult:
        max_tokens = int(req.max_tokens or 2048)
        payload: dict = {
            "model": self.provider["model"],
            "max_tokens": max_tokens,
            "system": req.system or _DEFAULT_SYSTEM,
            "messages": [{"role": "user", "content": req.prompt}],
        }
        budget = cfg.get("thinking_budget")
        if budget not in (None, "", 0, "0"):
            try:
                budget_int = min(int(budget), max_tokens - 1)
            except (TypeError, ValueError):
                budget_int = 0
            if budget_int > 0:
                payload["thinking"] = {"type": "enabled", "budget_tokens": budget_int}
                payload["temperature"] = 1.0
        if "temperature" not in payload:
            payload["temperature"] = 0.2
        stream = bool(cfg.get("stream"))
        if stream:
            payload["stream"] = True
        headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
        if api_key:
            headers["x-api-key"] = api_key
        url = self._endpoint_anthropic()
        with self._post(url, headers, payload, timeout) as resp:
            if not stream:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("type") == "error":
                    err = data.get("error") or {}
                    return AdapterResult(False, error=f"{err.get('type') or 'error'}：{err.get('message') or str(data)[:200]}")
                blocks = data.get("content") or []
                text = "".join(b.get("text") or "" for b in blocks if isinstance(b, dict) and b.get("type") == "text")
                usage = data.get("usage") or {}
                return AdapterResult(True, text=text, tokens_in=int(usage.get("input_tokens") or 0),
                                     tokens_out=int(usage.get("output_tokens") or 0))
            parts: list[str] = []
            usage = {}
            got = False
            for obj in self._sse(resp, req):
                got = True
                etype = obj.get("type")
                if etype == "message_start":
                    usage.update((obj.get("message") or {}).get("usage") or {})
                elif etype == "content_block_delta":
                    delta = obj.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        parts.append(delta["text"])
                elif etype == "message_delta":
                    u = obj.get("usage") or {}
                    if "output_tokens" in u:
                        usage["output_tokens"] = u["output_tokens"]
                elif etype == "error":
                    err = obj.get("error") or {}
                    return AdapterResult(False, error=f"{err.get('type') or 'error'}：{err.get('message') or str(obj)[:200]}")
            if not got:
                return AdapterResult(False, error="流式响应为空或格式不符合 Anthropic Messages 协议")
            return AdapterResult(True, text="".join(parts), tokens_in=int(usage.get("input_tokens") or 0),
                                 tokens_out=int(usage.get("output_tokens") or 0))

    # ---------- Gemini generateContent ----------
    def _run_gemini(self, req: AdapterRequest, api_key: str | None, cfg: dict, timeout: float) -> AdapterResult:
        gen: dict = {"maxOutputTokens": int(req.max_tokens or 2048), "temperature": 0.2}
        budget = cfg.get("thinking_budget")
        if budget not in (None, ""):
            try:
                gen["thinkingConfig"] = {"thinkingBudget": int(budget)}
            except (TypeError, ValueError):
                pass
        payload: dict = {
            "contents": [{"role": "user", "parts": [{"text": req.prompt}]}],
            "generationConfig": gen,
        }
        if req.system:
            payload["systemInstruction"] = {"parts": [{"text": req.system}]}
        stream = bool(cfg.get("stream"))
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["x-goog-api-key"] = api_key
        url = self._endpoint_gemini(stream)
        with self._post(url, headers, payload, timeout) as resp:
            if not stream:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("error"):
                    err = data["error"]
                    return AdapterResult(False, error=f"{err.get('status') or 'error'}：{err.get('message') or str(data)[:200]}")
                text, tokens_in, tokens_out, err = self._gemini_parse(data)
                if err:
                    return AdapterResult(False, error=err)
                return AdapterResult(True, text=text, tokens_in=tokens_in, tokens_out=tokens_out)
            parts: list[str] = []
            tokens_in = tokens_out = 0
            got = False
            for obj in self._sse(resp, req):
                got = True
                if obj.get("error"):
                    err = obj["error"]
                    return AdapterResult(False, error=f"{err.get('status') or 'error'}：{err.get('message') or str(obj)[:200]}")
                text, tin, tout, _ = self._gemini_parse(obj)
                if text:
                    parts.append(text)
                if tin:
                    tokens_in = tin
                if tout:
                    tokens_out = tout
            if not got:
                return AdapterResult(False, error="流式响应为空或格式不符合 Gemini 协议")
            return AdapterResult(True, text="".join(parts), tokens_in=tokens_in, tokens_out=tokens_out)

    @staticmethod
    def _gemini_parse(data: dict) -> tuple[str, int, int, str]:
        candidates = data.get("candidates") or []
        if not candidates:
            fb = data.get("promptFeedback") or {}
            if fb.get("blockReason"):
                return "", 0, 0, f"响应被拦截：{fb.get('blockReason')}"
            return "", 0, 0, f"响应格式不符合 Gemini 协议：{str(data)[:200]}"
        parts = (((candidates[0] or {}).get("content") or {}).get("parts")) or []
        text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict))
        usage = data.get("usageMetadata") or {}
        tokens_in = int(usage.get("promptTokenCount") or 0)
        tokens_out = int(usage.get("candidatesTokenCount") or 0)
        return text, tokens_in, tokens_out, ""

    # ---------- OpenAI Responses ----------
    def _run_responses(self, req: AdapterRequest, api_key: str | None, cfg: dict, timeout: float) -> AdapterResult:
        payload: dict = {
            "model": self.provider["model"],
            "input": req.prompt,
            "max_output_tokens": int(req.max_tokens or 2048),
        }
        if req.system:
            payload["instructions"] = req.system
        effort = str(cfg.get("reasoning_effort") or "").strip()
        if effort:
            payload["reasoning"] = {"effort": effort}
        else:
            payload["temperature"] = 0.2
        stream = bool(cfg.get("stream"))
        if stream:
            payload["stream"] = True
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        url = self._endpoint_responses()
        with self._post(url, headers, payload, timeout) as resp:
            if not stream:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("error"):
                    err = data["error"]
                    return AdapterResult(False, error=f"{err.get('code') or err.get('type') or 'error'}：{err.get('message') or str(data)[:200]}")
                text = data.get("output_text")
                if not text:
                    parts = []
                    for item in data.get("output") or []:
                        for c in (item or {}).get("content") or []:
                            if isinstance(c, dict) and c.get("type") in ("output_text", "text") and c.get("text"):
                                parts.append(c["text"])
                    text = "".join(parts)
                usage = data.get("usage") or {}
                return AdapterResult(True, text=text or "",
                                     tokens_in=int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0),
                                     tokens_out=int(usage.get("output_tokens") or usage.get("completion_tokens") or 0))
            parts: list[str] = []
            usage = {}
            got = False
            for obj in self._sse(resp, req):
                got = True
                etype = obj.get("type")
                if etype == "response.output_text.delta":
                    if obj.get("delta"):
                        parts.append(str(obj["delta"]))
                elif etype == "response.completed":
                    usage = ((obj.get("response") or {}).get("usage")) or {}
                elif etype in ("response.failed", "error"):
                    err = obj.get("error") or ((obj.get("response") or {}).get("error")) or {}
                    return AdapterResult(False, error=f"{err.get('code') or err.get('type') or 'error'}：{err.get('message') or str(obj)[:200]}")
            if not got:
                return AdapterResult(False, error="流式响应为空或格式不符合 OpenAI Responses 协议")
            return AdapterResult(True, text="".join(parts),
                                 tokens_in=int(usage.get("input_tokens") or 0),
                                 tokens_out=int(usage.get("output_tokens") or 0))

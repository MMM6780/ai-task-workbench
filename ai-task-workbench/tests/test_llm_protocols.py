"""Phase 1：多协议 LLM 适配器测试（OpenAI 兼容 / Anthropic / Gemini / Responses，含 SSE 流式聚合）。"""
from __future__ import annotations

import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.base import AdapterRequest  # noqa: E402
from workbench.adapters.llm import LLMAdapter  # noqa: E402


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        body = json.loads(raw.decode("utf-8") or "{}")
        self.server.requests.append({
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        })
        path = self.path
        if "streamGenerateContent" in path or ":generateContent" in path:
            if "streamGenerateContent" in path:
                self._sse([
                    {"candidates": [{"content": {"parts": [{"text": "Gem"}]}}]},
                    {"candidates": [{"content": {"parts": [{"text": "ini"}]}, "finishReason": "STOP"}],
                     "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 4}},
                ])
            else:
                self._json(200, {"candidates": [{"content": {"parts": [{"text": "Gemini ok"}]}}],
                                 "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3}})
            return
        if path.endswith("/messages"):
            self._json(200, {"content": [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "Anthropic ok"}],
                             "usage": {"input_tokens": 9, "output_tokens": 5}})
            return
        if path.endswith("/responses"):
            self._json(200, {"output_text": "Responses ok", "output": [],
                             "usage": {"input_tokens": 6, "output_tokens": 2}})
            return
        # OpenAI 兼容
        if body.get("stream"):
            self._sse([
                {"choices": [{"delta": {"content": "Hello "}}]},
                {"choices": [{"delta": {"content": "world"}}]},
                {"choices": [], "usage": {"prompt_tokens": 8, "completion_tokens": 3}},
            ])
            return
        self._json(200, {"choices": [{"message": {"content": "OpenAI ok"}}],
                         "usage": {"prompt_tokens": 4, "completion_tokens": 2}})

    def _json(self, code: int, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _sse(self, events: list[dict]):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            for ev in events:
                self.wfile.write(("data: " + json.dumps(ev) + "\n\n").encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (ConnectionError, OSError):
            pass  # 客户端在取消测试里主动断开，属于预期


class LLMProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
        self.server.requests = []
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def _run(self, protocol: str, cfg: dict | None = None, **req_kw):
        provider = {"base_url": self.base, "model": "test-model",
                    "config_json": json.dumps({"protocol": protocol, **(cfg or {})})}
        adapter = LLMAdapter(provider)
        ok, why = adapter.available()
        self.assertTrue(ok, why)
        req = AdapterRequest(capability="text", prompt="ping", system="sys", **req_kw)
        return adapter.run(req, api_key="sk-test")

    def test_openai_non_stream_and_auth_header(self):
        res = self._run("openai", {"reasoning_effort": "high"})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "OpenAI ok")
        self.assertEqual((res.tokens_in, res.tokens_out), (4, 2))
        req = self.server.requests[-1]
        self.assertTrue(req["path"].endswith("/v1/chat/completions"))
        self.assertEqual(req["headers"].get("authorization"), "Bearer sk-test")
        self.assertEqual(req["body"].get("reasoning_effort"), "high")
        self.assertEqual(req["body"]["messages"][0]["role"], "system")

    def test_openai_stream_aggregates_deltas_and_usage(self):
        res = self._run("openai", {"stream": True})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "Hello world")
        self.assertEqual((res.tokens_in, res.tokens_out), (8, 3))
        self.assertTrue(self.server.requests[-1]["body"]["stream"])

    def test_anthropic_messages_shape_and_headers(self):
        res = self._run("anthropic", {"thinking_budget": 2048}, max_tokens=4096)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "Anthropic ok")
        self.assertEqual((res.tokens_in, res.tokens_out), (9, 5))
        req = self.server.requests[-1]
        self.assertTrue(req["path"].endswith("/v1/messages"))
        self.assertEqual(req["headers"].get("x-api-key"), "sk-test")
        self.assertEqual(req["headers"].get("anthropic-version"), "2023-06-01")
        self.assertEqual(req["body"]["system"], "sys")
        self.assertEqual(req["body"]["thinking"]["budget_tokens"], 2048)

    def test_gemini_shape_headers_and_usage(self):
        res = self._run("gemini", {"thinking_budget": 1024})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "Gemini ok")
        self.assertEqual((res.tokens_in, res.tokens_out), (7, 3))
        req = self.server.requests[-1]
        self.assertIn("/v1beta/models/test-model:generateContent", req["path"])
        self.assertEqual(req["headers"].get("x-goog-api-key"), "sk-test")
        self.assertEqual(req["body"]["systemInstruction"]["parts"][0]["text"], "sys")
        self.assertEqual(req["body"]["generationConfig"]["thinkingConfig"]["thinkingBudget"], 1024)

    def test_gemini_stream_aggregates(self):
        res = self._run("gemini", {"stream": True})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "Gemini")
        self.assertEqual((res.tokens_in, res.tokens_out), (11, 4))
        self.assertIn("streamGenerateContent", self.server.requests[-1]["path"])
        self.assertIn("alt=sse", self.server.requests[-1]["path"])

    def test_openai_responses_shape(self):
        res = self._run("openai_responses", {"reasoning_effort": "medium"})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.text, "Responses ok")
        self.assertEqual((res.tokens_in, res.tokens_out), (6, 2))
        req = self.server.requests[-1]
        self.assertTrue(req["path"].endswith("/v1/responses"))
        self.assertEqual(req["body"].get("instructions"), "sys")
        self.assertEqual(req["body"].get("reasoning"), {"effort": "medium"})

    def test_cancel_check_interrupts_stream(self):
        calls = {"n": 0}

        def cancel_check() -> bool:
            calls["n"] += 1
            return calls["n"] > 1

        res = self._run("openai", {"stream": True}, cancel_check=cancel_check)
        self.assertFalse(res.ok)
        self.assertIn("任务已取消", res.error)


if __name__ == "__main__":
    unittest.main()

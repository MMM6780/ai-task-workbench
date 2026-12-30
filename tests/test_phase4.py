"""Phase 4（v1.0）测试：访问口令、密钥轮换、审计导出 CSV、版本检查、图标与界面冒烟。"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench import __version__  # noqa: E402
from workbench.api import FileResponse, build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.security.vault import Vault  # noqa: E402
from workbench.server import create_server  # noqa: E402
from workbench.services import audit, security, version_check  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_p4_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class SecurityServiceTests(unittest.TestCase):
    def setUp(self):
        security.revoke_all()
        self.wb = make_wb()

    def tearDown(self):
        security.revoke_all()

    def test_default_disabled_and_allowed(self):
        self.assertFalse(security.is_enabled(self.wb.db))
        self.assertTrue(security.request_allowed(self.wb.db, "/api/tasks", None))

    def test_pin_length_validation(self):
        with self.assertRaises(ValueError):
            security.set_pin(self.wb.db, "12")
        with self.assertRaises(ValueError):
            security.set_pin(self.wb.db, "x" * 40)

    def test_pin_hashed_not_plaintext(self):
        security.set_pin(self.wb.db, "2468")
        cfg = self.wb.db.setting_get("security", {})
        self.assertTrue(cfg["enabled"])
        self.assertNotIn("2468", json.dumps(cfg))
        self.assertEqual(len(cfg["hash"]), 64)
        self.assertTrue(security.verify_pin(self.wb.db, "2468"))
        self.assertFalse(security.verify_pin(self.wb.db, "0000"))

    def test_login_token_and_gate(self):
        security.set_pin(self.wb.db, "abcd")
        self.assertIsNone(security.login(self.wb.db, "wrong"))
        self.assertFalse(security.request_allowed(self.wb.db, "/api/tasks", None))
        self.assertTrue(security.request_allowed(self.wb.db, "/api/health", None))
        self.assertTrue(security.request_allowed(self.wb.db, "/api/auth/status", None))
        token = security.login(self.wb.db, "abcd")
        self.assertTrue(security.request_allowed(self.wb.db, "/api/tasks", token))
        security.revoke_token(token)
        self.assertFalse(security.request_allowed(self.wb.db, "/api/tasks", token))

    def test_disable_requires_current_pin(self):
        security.set_pin(self.wb.db, "abcd")
        token = security.login(self.wb.db, "abcd")
        with self.assertRaises(ValueError):
            security.disable_pin(self.wb.db, "nope")
        security.disable_pin(self.wb.db, "abcd")
        self.assertFalse(security.is_enabled(self.wb.db))
        self.assertFalse(security.token_valid(token))
        self.assertTrue(security.request_allowed(self.wb.db, "/api/tasks", None))

    def test_settings_endpoint_enables_pin_and_returns_token(self):
        router = build_router(self.wb)
        status, data = router.dispatch("POST", "/api/settings/security", body={"pin": "1234"})
        self.assertEqual((status, data["enabled"]), (200, True))
        self.assertTrue(data.get("token"))
        status, data = router.dispatch("GET", "/api/settings", headers={"X-Auth-Token": data["token"]})
        self.assertTrue(data["security"]["enabled"])
        status, data = router.dispatch("POST", "/api/auth/login", body={"pin": "1234"})
        self.assertTrue(data["authenticated"])
        from workbench.api.http import ApiError
        with self.assertRaises(ApiError) as ctx:
            router.dispatch("POST", "/api/auth/login", body={"pin": "0000"})
        self.assertEqual(ctx.exception.status, 401)


class AuthHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        security.revoke_all()
        cls.wb = make_wb()
        cfg = AppConfig(data_dir=cls.wb.config.data_dir, port=0)
        cls.server = create_server(cfg, cls.wb, port_tries=1)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        security.revoke_all()

    def tearDown(self):
        if security.is_enabled(self.wb.db):
            security.disable_pin(self.wb.db, "1234")

    def _call(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(headers or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8")), resp.headers
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8")), exc.headers

    def test_auth_gate_over_http(self):
        status, data, _ = self._call("POST", "/api/settings/security", {"pin": "1234"})
        self.assertEqual(status, 200)
        token = data["token"]
        # 公开路径可访问；受保护路径无令牌 401
        status, data, _ = self._call("GET", "/api/health")
        self.assertEqual(status, 200)
        status, data, _ = self._call("GET", "/api/tasks")
        self.assertEqual(status, 401)
        status, data, _ = self._call("GET", "/api/auth/status")
        self.assertTrue(data["enabled"])
        self.assertFalse(data["authenticated"])
        # 错误口令 401，正确口令返回令牌 + Set-Cookie
        status, data, _ = self._call("POST", "/api/auth/login", {"pin": "0000"})
        self.assertEqual(status, 401)
        status, data, hdrs = self._call("POST", "/api/auth/login", {"pin": "1234"})
        self.assertEqual(status, 200)
        self.assertIn("wb_token=", hdrs.get("Set-Cookie") or "")
        token = data["token"]
        # 请求头携带令牌可访问
        status, data, _ = self._call("GET", "/api/tasks", headers={"X-Auth-Token": token})
        self.assertEqual(status, 200)
        # Cookie 携带令牌可访问
        status, data, _ = self._call("GET", "/api/tasks", headers={"Cookie": f"wb_token={token}"})
        self.assertEqual(status, 200)
        # 退出后令牌失效
        status, _, hdrs = self._call("POST", "/api/auth/logout", {}, headers={"X-Auth-Token": token})
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", hdrs.get("Set-Cookie") or "")
        status, _, _ = self._call("GET", "/api/tasks", headers={"X-Auth-Token": token})
        self.assertEqual(status, 401)
        # 静态界面仍可访问（登录遮罩由前端渲染）
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)


class KeyRotationTests(unittest.TestCase):
    def setUp(self):
        self.wb = make_wb()
        self.wb.add_provider("测试提供方", "text", "llm", base_url="https://example.com/v1", model="m")
        pid = self.wb.db.query_one("SELECT id FROM providers ORDER BY id DESC LIMIT 1")["id"]
        self.pid = pid
        self.key = self.wb.add_key(pid, "主账号", "sk-old-1111", 1)

    def _cipher(self, key_id: int) -> str:
        return self.wb.db.query_one("SELECT ciphertext FROM api_keys WHERE id = ?", (key_id,))["ciphertext"]

    def test_rotate_key_updates_secret_and_hint(self):
        self.wb.db.execute("UPDATE api_keys SET status = 'cooling', fail_count = 3, cooldown_until = '2099-01-01T00:00:00' WHERE id = ?", (self.key["id"],))
        old_cipher = self._cipher(self.key["id"])
        router = build_router(self.wb)
        status, data = router.dispatch("POST", f"/api/keys/{self.key['id']}/rotate", body={"secret": "sk-new-9999"})
        self.assertEqual(status, 200)
        self.assertEqual(data["key"]["hint"], "****9999")
        new_cipher = self._cipher(self.key["id"])
        self.assertNotEqual(old_cipher, new_cipher)
        self.assertEqual(self.wb.vault.decrypt(new_cipher), "sk-new-9999")
        row = self.wb.db.query_one("SELECT status, fail_count, cooldown_until FROM api_keys WHERE id = ?", (self.key["id"],))
        self.assertEqual((row["status"], row["fail_count"], row["cooldown_until"]), ("active", 0, None))

    def test_rotate_key_validation(self):
        with self.assertRaises(ValueError):
            self.wb.rotate_key(self.key["id"], "  ")
        with self.assertRaises(ValueError):
            self.wb.rotate_key(999999, "sk-x")

    def test_rotate_master_key_reencrypts_all(self):
        key2 = self.wb.add_key(self.pid, "备用", "sk-second-2222", 2)
        old_key_bytes = self.wb.vault._load_or_create_key()
        old_ciphers = [self._cipher(self.key["id"]), self._cipher(key2["id"])]
        result = self.wb.rotate_master_key()
        self.assertEqual(result["rotated"], 2)
        new_key_bytes = self.wb.vault._load_or_create_key()
        self.assertNotEqual(old_key_bytes, new_key_bytes)
        new_ciphers = [self._cipher(self.key["id"]), self._cipher(key2["id"])]
        self.assertTrue(all(a != b for a, b in zip(old_ciphers, new_ciphers)))
        self.assertEqual(self.wb.vault.decrypt(new_ciphers[0]), "sk-old-1111")
        self.assertEqual(self.wb.vault.decrypt(new_ciphers[1]), "sk-second-2222")
        # 重启后（重新加载密钥文件）仍能解密
        fresh = Vault(self.wb.config.vault_key_path)
        self.assertEqual(fresh.decrypt(new_ciphers[0]), "sk-old-1111")
        # 旧密钥无法解开新密文
        old_vault = Vault(self.wb.config.vault_key_path)
        old_vault._key = old_key_bytes
        with self.assertRaises(Exception):
            old_vault.decrypt(new_ciphers[0])

    def test_rotate_master_via_api(self):
        router = build_router(self.wb)
        status, data = router.dispatch("POST", "/api/security/rotate-master", body={})
        self.assertEqual((status, data["rotated"]), (200, 1))


class AuditExportTests(unittest.TestCase):
    def test_export_csv(self):
        wb = make_wb()
        audit.log(wb.db, "boss", "demo_action", "settings", "x", {"备注": "中文"})
        router = build_router(wb)
        status, payload = router.dispatch("GET", "/api/audit/export")
        self.assertEqual(status, 200)
        self.assertIsInstance(payload, FileResponse)
        text = payload.content.decode("utf-8")
        self.assertTrue(text.startswith("\ufeff"))
        self.assertIn("id,ts,actor,action,entity_type,entity_id,detail_json", text)
        self.assertIn("demo_action", text)
        self.assertIn("中文", text)
        self.assertEqual(payload.content_type, "text/csv; charset=utf-8")


class _FakeResp:
    def __init__(self, body: str):
        self.body = body

    def read(self, _n: int = -1) -> bytes:
        return self.body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class VersionCheckTests(unittest.TestCase):
    def test_empty_url(self):
        r = version_check.check_update("1.0.0", "")
        self.assertFalse(r["has_update"])
        self.assertIn("note", r)

    def test_bad_scheme(self):
        r = version_check.check_update("1.0.0", "ftp://example.com/v")
        self.assertFalse(r["has_update"])
        self.assertIn("error", r)

    def test_newer_available_json(self):
        with mock.patch.object(version_check.urllib.request, "urlopen", return_value=_FakeResp('{"version":"1.2.0","notes":"修复若干问题"}')):
            r = version_check.check_update("1.0.0", "https://example.com/latest.json")
        self.assertTrue(r["has_update"])
        self.assertEqual(r["latest"], "1.2.0")
        self.assertEqual(r["notes"], "修复若干问题")

    def test_plain_text_and_same_version(self):
        with mock.patch.object(version_check.urllib.request, "urlopen", return_value=_FakeResp("1.0.0\n")):
            r = version_check.check_update("1.0.0", "https://example.com/latest.txt")
        self.assertFalse(r["has_update"])
        self.assertEqual(r["latest"], "1.0.0")

    def test_network_error_degrades(self):
        with mock.patch.object(version_check.urllib.request, "urlopen", side_effect=OSError("offline")):
            r = version_check.check_update("1.0.0", "https://example.com/latest.json")
        self.assertFalse(r["has_update"])
        self.assertIn("检查更新失败", r["error"])

    def test_api_endpoint_with_configured_url(self):
        wb = make_wb()
        router = build_router(wb)
        status, data = router.dispatch("POST", "/api/settings/update", body={"url": "https://example.com/latest.json"})
        self.assertEqual(status, 200)
        with mock.patch.object(version_check.urllib.request, "urlopen", return_value=_FakeResp('{"version":"9.9.9"}')):
            status, data = router.dispatch("GET", "/api/version/check")
        self.assertEqual(status, 200)
        self.assertTrue(data["has_update"])
        self.assertEqual(data["current"], __version__)
        with self.assertRaises(ValueError):
            router.dispatch("POST", "/api/settings/update", body={"url": "not-a-url"})


class UiAndPerfTests(unittest.TestCase):
    def test_icon_and_ui_smoke(self):
        root = Path(__file__).resolve().parents[1]
        icon = root / "workbench" / "ui" / "icon.ico"
        self.assertTrue(icon.exists())
        self.assertEqual(icon.read_bytes()[:4], b"\x00\x00\x01\x00")
        ui_dir = root / "workbench" / "ui"
        html = "\n".join(
            p.read_text(encoding="utf-8")
            for p in [ui_dir / "index.html", *sorted((ui_dir / "js").glob("*.js")), *sorted((ui_dir / "css").glob("*.css"))]
        )
        for text in ("访问口令", "导出 CSV", "轮换主密钥", "检查更新", "rotateKey", "showLogin", "/api/audit/export"):
            self.assertIn(text, html)
        spec = (root / "AI任务工作台.spec").read_text(encoding="utf-8")
        self.assertIn('icon="workbench/ui/icon.ico"', spec)
        self.assertIn("workbench.api.security", spec)
        self.assertIn("workbench.services.version_check", spec)

    def test_version_and_settings_fields(self):
        self.assertEqual(__version__, "1.0.0")
        wb = make_wb()
        status, data = build_router(wb).dispatch("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertEqual(data["version"], "1.0.0")
        self.assertEqual(data["security"], {"enabled": False})
        self.assertEqual(data["update"], {"url": ""})

    def test_startup_baseline_under_3s(self):
        t0 = time.perf_counter()
        wb = make_wb()
        status, data = build_router(wb).dispatch("GET", "/api/health")
        elapsed = time.perf_counter() - t0
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertLess(elapsed, 3.0, f"启动基线超出 3s：{elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()

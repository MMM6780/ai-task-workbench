"""接口层测试：路由表分发、HTTP 往返、错误码与静态界面。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api import ApiError, build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.server import create_server  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_api_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class RouterTests(unittest.TestCase):
    def test_dispatch_path_params_and_query(self):
        wb = make_wb()
        router = build_router(wb)
        status, data = router.dispatch("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        status, data = router.dispatch("POST", "/api/tasks", body={"title": "测试任务", "description": "交付一份说明"})
        self.assertTrue(data["ok"])
        tid = data["task"]["id"]
        status, data = router.dispatch("GET", f"/api/tasks/{tid}", query={"x": "1"})
        self.assertEqual(data["task"]["id"], tid)
        status, data = router.dispatch("POST", f"/api/tasks/{tid}/approve", body={"opinion": "好"})
        self.assertTrue(data["ok"])

    def test_unknown_route_and_unknown_action(self):
        router = build_router(make_wb())
        with self.assertRaises(ApiError) as ctx:
            router.dispatch("GET", "/api/nope")
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(ApiError) as ctx:
            router.dispatch("POST", "/api/tasks/t1/nope")
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.message, "未知操作")

    def test_routes_are_declared(self):
        routes = build_router(make_wb()).routes()
        self.assertIn(("POST", "/api/tasks/{task_id}/approve"), routes)
        self.assertIn(("GET", "/api/tasks"), routes)
        self.assertIn(("POST", "/api/shutdown"), routes)
        self.assertIn(("POST", "/api/keys/{key_id}/enable"), routes)
        self.assertIn(("POST", "/api/teams/{team_id}/roles"), routes)
        self.assertIn(("GET", "/api/env/eda"), routes)
        self.assertIn(("POST", "/api/settings/eda"), routes)


class HttpRoundTripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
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

    def _call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_health_and_static(self):
        status, data = self._call("GET", "/api/health")
        self.assertEqual((status, data["ok"]), (200, True))
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        self.assertIn("AI 任务工作台", html)

    def test_task_lifecycle_over_http(self):
        status, data = self._call("POST", "/api/tasks", {"title": "接口测试", "description": "验证接口层"})
        self.assertEqual(status, 200)
        tid = data["task"]["id"]
        from workbench.domain import stages as S

        status, data = self._call("GET", f"/api/tasks/{tid}")
        self.assertEqual(data["task"]["stage"], S.STAGE_G1)
        status, data = self._call("POST", f"/api/tasks/{tid}/approve", {"opinion": "准确"})
        self.assertEqual(data["task"]["stage"], S.STAGE_G2)

    def test_error_responses(self):
        status, data = self._call("GET", "/api/tasks/not-exist")
        self.assertEqual(status, 404)
        self.assertFalse(data["ok"])
        status, data = self._call("POST", "/api/tasks", {"title": "校验测试", "description": "用于校验错误码"})
        tid = data["task"]["id"]
        status, data = self._call("POST", f"/api/tasks/{tid}/supplement", {"opinion": ""})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        status, data = self._call("POST", "/api/tasks/x/whatever", {})
        self.assertEqual(status, 404)
        self.assertEqual(data["error"], "未知操作")

    def test_catalog_and_system(self):
        status, data = self._call("GET", "/api/providers")
        self.assertTrue(data["ok"])
        self.assertTrue(len(data["providers"]) >= 1)
        status, data = self._call("GET", "/api/teams")
        self.assertTrue(data["ok"])
        status, data = self._call("GET", "/api/settings")
        self.assertIn("approval_template", data)
        status, data = self._call("GET", "/api/stats")
        self.assertTrue(data["ok"])

    def test_execution_policy_over_http(self):
        status, data = self._call("GET", "/api/settings")
        self.assertIn("execution", data)
        self.assertIn("concurrency", data["execution"])
        status, data = self._call("POST", "/api/settings/execution", {"concurrency": 3, "max_attempts": 2})
        self.assertEqual((status, data["ok"]), (200, True))
        self.assertEqual(data["execution"]["concurrency"], 3)
        self.assertEqual(data["execution"]["max_attempts"], 2)
        status, data = self._call("POST", "/api/settings/execution", {"concurrency": 99})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        # 恢复默认，避免影响其它用例
        self._call("POST", "/api/settings/execution", {"concurrency": 2, "max_attempts": 3, "max_calls_per_task": 40})

    def test_resume_blocked_task_over_http(self):
        from workbench.domain import stages as S
        status, data = self._call("POST", "/api/tasks", {"title": "受阻恢复测试", "description": "验证继续执行接口"})
        tid = data["task"]["id"]
        # 人为制造受阻：停在执行阶段且状态 blocked
        self.wb._set_task(tid, stage=S.STAGE_EXECUTING, status=S.STATUS_BLOCKED, error="模拟受阻")
        status, data = self._call("POST", f"/api/tasks/{tid}/resume", {})
        self.assertEqual((status, data["ok"]), (200, True))
        # 无子任务时执行会再次受阻，但接口本身应正常返回最新详情
        self.assertIn("stage", data["task"])
        # 非受阻任务调用应报 400
        status, data = self._call("POST", "/api/tasks", {"title": "正常任务", "description": "不应可继续"})
        tid2 = data["task"]["id"]
        status, data = self._call("POST", f"/api/tasks/{tid2}/resume", {})
        self.assertEqual(status, 400)

    def test_key_enable_over_http(self):
        status, data = self._call("POST", "/api/providers", {
            "name": "测试提供方", "capability": "text", "adapter": "llm",
            "base_url": "http://127.0.0.1:1/v1", "model": "m",
        })
        pid = data["id"]
        status, data = self._call("POST", "/api/keys", {
            "provider_id": pid, "label": "k1", "secret": "sk-test-123456", "weight": 1,
        })
        kid = data["key"]["id"]
        self.wb.db.execute("UPDATE api_keys SET status = 'cooling', fail_count = 3 WHERE id = ?", (kid,))
        status, data = self._call("POST", f"/api/keys/{kid}/enable", {})
        self.assertEqual((status, data["ok"]), (200, True))
        row = self.wb.db.query_one("SELECT * FROM api_keys WHERE id = ?", (kid,))
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["fail_count"], 0)

    def test_team_add_role_over_http(self):
        status, data = self._call("POST", "/api/teams", {
            "name": "HTTP 测试团队", "description": "加角色",
            "roles": [{"role_key": "r1", "name": "甲", "duty": "先做", "capability": "text"}],
        })
        self.assertEqual(status, 200)
        tid = data["id"]
        status, data = self._call("POST", f"/api/teams/{tid}/roles", {
            "role_key": "r2", "name": "乙", "duty": "后做", "capability": "text",
            "input_artifacts": ["草稿"], "output_artifacts": ["成稿"],
        })
        self.assertEqual((status, data["ok"]), (200, True))
        status, data = self._call("GET", "/api/teams")
        team = [t for t in data["teams"] if t["id"] == tid][0]
        self.assertEqual([r["name"] for r in team["roles"]], ["甲", "乙"])
        self.assertEqual(team["roles"][1]["input_artifacts"], ["草稿"])

    def test_backup_export_and_import_over_http(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/backup/export", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/zip", resp.headers.get("Content-Type", ""))
            self.assertIn("attachment", resp.headers.get("Content-Disposition", ""))
            content = resp.read()
        self.assertTrue(content.startswith(b"PK"))
        # 导入备份（zip 原始字节）
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/backup/import",
            data=content,
            method="POST",
            headers={"Content-Type": "application/zip"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(result["ok"])
        self.assertTrue(Path(result["safety_backup"]).exists())
        # 非法请求：空包 / 非 zip 返回 400
        status, data = self._call("POST", "/api/backup/import", {})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/backup/import",
            data=b"garbage",
            method="POST",
            headers={"Content-Type": "application/zip"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)
        self.assertIn("zip", json.loads(ctx.exception.read().decode("utf-8"))["error"])


if __name__ == "__main__":
    unittest.main()

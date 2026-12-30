"""Phase 3.4：交付包自动打包（已完成任务可一键导出 zip，含交付说明/方案/报告/子任务结果/证据/清单）。"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import threading
import urllib.request
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api import FileResponse, build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.server import create_server  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_deliv_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


def complete_task(wb: Workbench, title: str = "交付包测试", desc: str = "输出一份说明文档") -> dict:
    t = wb.submit(title, desc)
    t = wb.approve(t["id"])   # G1 -> G2
    t = wb.approve(t["id"])   # G2 -> G3
    t = wb.approve(t["id"])   # G3 -> executing -> G4
    t = wb.approve(t["id"])   # G4 -> summarizing -> completed
    assert t["stage"] == S.STAGE_COMPLETED, t["stage"]
    return wb.task_detail(t["id"])


class DeliveryTests(unittest.TestCase):
    def test_requires_completed_task(self):
        wb = make_wb()
        t = wb.submit("未完成任务", "x")
        with self.assertRaises(ValueError):
            wb.export_delivery(t["id"])
        with self.assertRaises(LookupError):
            wb.export_delivery("task_missing")

    def test_bundle_structure_manifest_and_artifacts(self):
        wb = make_wb()
        detail = complete_task(wb, "测试/交付*包", "输出一份不超过 200 字的说明")
        tid = detail["id"]
        filename, data = wb.export_delivery(tid)
        self.assertTrue(filename.endswith(".zip"))
        self.assertTrue(filename.startswith("交付包-"))
        self.assertNotIn("/", filename)
        self.assertNotIn("*", filename)

        zf = zipfile.ZipFile(io.BytesIO(data))
        names = set(zf.namelist())
        for expected in ("00_交付说明.md", "01_需求规格.json", "02_方案.json", "03_交付报告.md",
                         "04_审批记录.json", "05_知识库清单.json", "evidence/executions.json", "manifest.json"):
            self.assertIn(expected, names)
        self.assertTrue(any(n.startswith("subtasks/") for n in names))
        # 文件名安全化：zip 内不应出现标题里的 / 或 *
        for n in names:
            self.assertNotIn("*", n)
            self.assertFalse(n.startswith("/"))

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(manifest["task_id"], tid)
        self.assertEqual(manifest["title"], "测试/交付*包")
        self.assertGreaterEqual(len(manifest["files"]), 7)
        for item in manifest["files"]:
            content = zf.read(item["path"])
            self.assertEqual(item["bytes"], len(content))
            self.assertEqual(item["sha256"], hashlib.sha256(content).hexdigest())
        self.assertIn("00_交付说明.md", zf.read("00_交付说明.md").decode("utf-8"))
        self.assertIn("测试/交付*包", zf.read("00_交付说明.md").decode("utf-8"))
        self.assertIn("测试/交付*包", zf.read("03_交付报告.md").decode("utf-8"))
        plan = json.loads(zf.read("02_方案.json").decode("utf-8"))
        self.assertIn("subtasks", plan)
        self.assertIn("evidence", manifest)

        # 数据目录留档 + 审计
        artifact = Path(wb.config.data_dir) / "artifacts" / tid / filename
        self.assertTrue(artifact.exists())
        self.assertEqual(artifact.read_bytes(), data)
        row = wb.db.query_one("SELECT * FROM audit_log WHERE action = 'export_delivery' ORDER BY id DESC LIMIT 1")
        self.assertIsNotNone(row)
        self.assertEqual(row["entity_id"], tid)

    def test_bundle_includes_eda_evidence(self):
        wb = make_wb()
        wb.config.eda_executable = sys.executable
        wb.registry.eda_env = None
        t = wb.submit("证据交付任务", "第一个子任务走 EDA 写入回读校验")
        t = wb.approve(t["id"])
        subs = wb.subtasks(t["id"])
        wb.db.execute("UPDATE tasks SET capability = 'eda' WHERE id = ?", (subs[0]["id"],))
        row = wb.db.query_one("SELECT plan_json FROM tasks WHERE id = ?", (t["id"],))
        plan = json.loads(row["plan_json"])
        plan["subtasks"][0]["capability"] = "eda"
        plan["subtasks"][0]["eda_args"] = ["-c", "print('saved ok')"]
        plan["subtasks"][0]["verify_args"] = ["-c", "print('{\"ok\": true, \"nets\": 3}')"]
        wb.db.execute("UPDATE tasks SET plan_json = ? WHERE id = ?", (json.dumps(plan, ensure_ascii=False), t["id"]))
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])   # G4 -> summarizing -> completed
        self.assertEqual(t["stage"], S.STAGE_COMPLETED)

        filename, data = wb.export_delivery(t["id"])
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = zf.namelist()
        ev_files = [n for n in names if n.startswith("evidence/") and not n.endswith("executions.json")]
        self.assertEqual(len(ev_files), 1)
        ev = json.loads(zf.read(ev_files[0]).decode("utf-8"))
        self.assertEqual(ev["kind"], "eda_write_verify")
        self.assertTrue(ev["verified"])
        execs = json.loads(zf.read("evidence/executions.json").decode("utf-8"))
        self.assertTrue(any((e.get("evidence") or {}).get("verified") for e in execs))
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(manifest["evidence"]["subtasks_with_evidence"], 1)
        self.assertEqual(manifest["evidence"]["subtasks_verified"], 1)
        self.assertGreaterEqual(manifest["evidence"]["executions_with_evidence"], 1)
        # 子任务 md 里带证据摘要
        sub_md = zf.read([n for n in names if n.startswith("subtasks/")][0]).decode("utf-8")
        self.assertIn("回读校验：通过", sub_md)

    def test_detail_delivery_flag(self):
        wb = make_wb()
        t = wb.submit("标记测试", "x")
        self.assertFalse(wb.task_detail(t["id"])["delivery"]["available"])
        detail = complete_task(wb, "标记测试二", "x")
        self.assertTrue(detail["delivery"]["available"])

    def test_api_delivery_download(self):
        wb = make_wb()
        router = build_router(wb)
        self.assertIn(("GET", "/api/tasks/{task_id}/delivery"), router.routes())
        detail = complete_task(wb, "接口交付包", "x")
        status, payload = router.dispatch("GET", f"/api/tasks/{detail['id']}/delivery")
        self.assertEqual(status, 200)
        self.assertIsInstance(payload, FileResponse)
        self.assertEqual(payload.content_type, "application/zip")
        self.assertTrue(payload.filename.endswith(".zip"))
        zf = zipfile.ZipFile(io.BytesIO(payload.content))
        self.assertIn("manifest.json", zf.namelist())
        # 未完成任务返回参数错误（走 server 统一转 400）
        t2 = wb.submit("未完成接口任务", "x")
        with self.assertRaises(ValueError):
            router.dispatch("GET", f"/api/tasks/{t2['id']}/delivery")
        with self.assertRaises(LookupError):
            router.dispatch("GET", "/api/tasks/task_missing/delivery")


class DeliveryHttpTests(unittest.TestCase):
    def test_delivery_download_over_http_with_chinese_filename(self):
        wb = make_wb()
        detail = complete_task(wb, "中文标题交付包", "x")
        cfg = AppConfig(data_dir=wb.config.data_dir, port=0)
        server = create_server(cfg, wb, port_tries=1)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tasks/{detail['id']}/delivery", timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "application/zip")
                disposition = resp.headers.get("Content-Disposition") or ""
                self.assertIn("filename*=UTF-8''", disposition)
                body = resp.read()
            names = zipfile.ZipFile(io.BytesIO(body)).namelist()
            self.assertIn("manifest.json", names)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

"""主动通知测试：到达审批关 / 完成 / 出错时写入通知并触发弹窗回调。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.server import create_server  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402
from workbench.services.notify import KIND_APPROVAL, KIND_COMPLETED, KIND_ERROR, Notifier  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_notify_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class NotifierUnitTests(unittest.TestCase):
    def test_push_dedupe_list_and_ack(self):
        wb = make_wb()
        n = wb.notifier
        seen = []
        n.add_sink(seen.append)
        a = n.push("t1", KIND_APPROVAL, "请审批", "正文")
        b = n.push("t1", KIND_APPROVAL, "请审批", "正文")  # 同内容未读 → 复用
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(seen), 1)
        self.assertEqual(n.unread_count(), 1)
        self.assertEqual(n.latest_id(), a["id"])
        self.assertEqual(len(n.list()), 1)
        self.assertEqual(n.ack(ids=[a["id"]]), 1)
        self.assertEqual(n.unread_count(), 0)
        # 已读后再推同内容 → 新通知
        c = n.push("t1", KIND_APPROVAL, "请审批", "正文")
        self.assertNotEqual(c["id"], a["id"])
        self.assertEqual(n.ack(all_=True), 1)
        self.assertEqual(n.unread_count(), 0)


class EngineNotificationTests(unittest.TestCase):
    def test_each_gate_and_completion_push_notifications(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研三款产品，交付 800 字纪要。")
        notes = wb.notifier.list()
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["kind"], KIND_APPROVAL)
        self.assertEqual(notes[0]["task_id"], t["id"])
        self.assertIn("提交确认", notes[0]["title"])
        self.assertIn(t["spec"]["restatement"], notes[0]["message"])
        self.assertEqual(notes[0]["action"], "approve")
        # 重复驱动同一审批关不重复推送
        wb._drive(t["id"])
        self.assertEqual(len(wb.notifier.list()), 1)

        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G2)
        latest = wb.notifier.list()[-1]
        self.assertEqual(latest["kind"], KIND_APPROVAL)
        self.assertIn("方案审批", latest["title"])
        self.assertIn("子任务", latest["message"])

        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G3)
        latest = wb.notifier.list()[-1]
        self.assertIn("执行前确认", latest["title"])
        self.assertIn("预估成本", latest["message"])

        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G4)
        latest = wb.notifier.list()[-1]
        self.assertIn("结果验收", latest["title"])

        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_COMPLETED)
        latest = wb.notifier.list()[-1]
        self.assertEqual(latest["kind"], KIND_COMPLETED)
        self.assertIn("任务已完成", latest["title"])
        self.assertEqual(latest["action"], "view")
        self.assertEqual(len(wb.notifier.list()), 5)

    def test_stage_exception_pushes_error_notification(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研三款产品。")

        def boom(task):
            raise RuntimeError("模型服务超时")

        wb._do_planning = boom
        t = wb.approve(t["id"])
        self.assertEqual(t["status"], S.STATUS_BLOCKED)
        latest = wb.notifier.list()[-1]
        self.assertEqual(latest["kind"], KIND_ERROR)
        self.assertIn("出现问题", latest["title"])
        self.assertIn("模型服务超时", latest["message"])
        self.assertEqual(latest["action"], "fix")

    def test_disabled_gate_does_not_notify(self):
        wb = make_wb()
        tmpl = wb.approval_template()
        tmpl["gates"][S.STAGE_G1]["enabled"] = False
        wb.db.setting_set("approval_template", tmpl)
        t = wb.submit("写一份调研纪要", "调研产品。")
        self.assertEqual(t["stage"], S.STAGE_G2)
        notes = wb.notifier.list()
        self.assertEqual(len(notes), 1)
        self.assertIn("方案审批", notes[0]["title"])


class NotificationHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wb = make_wb()
        cfg = AppConfig(data_dir=cls.wb.config.data_dir, port=0)
        cls.server = create_server(cfg, cls.wb, port_tries=1)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_list_ack_and_presence(self):
        data = self._call("POST", "/api/tasks", {"title": "通知测试", "description": "验证通知接口"})
        tid = data["task"]["id"]
        data = self._call("GET", "/api/notifications")
        self.assertTrue(data["ok"])
        mine = [n for n in data["notifications"] if n["task_id"] == tid]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["kind"], KIND_APPROVAL)
        self.assertGreaterEqual(data["unread"], 1)
        self.assertGreaterEqual(data["latest_id"], mine[0]["id"])
        acked = self._call("POST", "/api/notifications/ack", {"ids": [mine[0]["id"]]})
        self.assertTrue(acked["ok"])
        self.assertEqual(acked["acked"], 1)
        data = self._call("GET", f"/api/notifications?after_id={mine[0]['id']}")
        self.assertFalse(any(n["id"] == mine[0]["id"] for n in data["notifications"]))
        self.assertTrue(self._call("POST", "/api/ui/presence", {"focused": True, "visible": True})["ok"])


class PresenceTests(unittest.TestCase):
    def test_presence_and_desktop_sink(self):
        from workbench import desktop
        from workbench import server as srv
        p = desktop.Presence(ttl=0.2)
        self.assertFalse(p.attended())
        p.mark(True, True)
        self.assertTrue(p.attended())
        p.mark(True, False)
        self.assertFalse(p.attended())
        # 界面正被用户看着时，桌面 sink 不再弹系统窗口；无人看着时才弹
        calls = []
        orig_popup, orig_presence = desktop.notify_popup, desktop.PRESENCE
        desktop.notify_popup = lambda t, m: calls.append((t, m))
        desktop.PRESENCE = desktop.Presence()
        try:
            srv._desktop_sink({"title": "t", "message": "m"})
            self.assertEqual(len(calls), 1)
            desktop.PRESENCE.mark(True, True)
            srv._desktop_sink({"title": "t", "message": "m"})
            self.assertEqual(len(calls), 1)
        finally:
            desktop.notify_popup = orig_popup
            desktop.PRESENCE = orig_presence


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Phase 1：任务搜索分页、子任务增删改、单子任务重试、报告 Markdown、超时提醒、提供方编辑测试。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.base import AdapterResult  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_ops_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class TaskOpsTests(unittest.TestCase):
    def _to_g2(self, wb, title="任务", goal="目标"):
        t = wb.submit(title, goal)
        return wb.approve(t["id"])

    def test_search_tasks_filters_and_pagination(self):
        wb = make_wb()
        a = wb.submit("写周报", "整理本周进展")
        b = wb.submit("调研竞品", "调研三款竞品")
        c = wb.submit("周报模板整理", "整理模板")
        wb.approve(c["id"])  # c 进入 g2 等待审批
        for _ in range(4):
            wb.approve(a["id"])  # a 走到完成

        res = wb.search_tasks(q="周报")
        self.assertEqual(res["total"], 2)
        self.assertEqual({x["id"] for x in res["tasks"]}, {a["id"], c["id"]})

        res = wb.search_tasks(q="周报", status=S.STATUS_COMPLETED)
        self.assertEqual([x["id"] for x in res["tasks"]], [a["id"]])

        page1 = wb.search_tasks(limit=2, offset=0)
        page2 = wb.search_tasks(limit=2, offset=2)
        self.assertEqual(page1["total"], 3)
        self.assertEqual(len(page1["tasks"]), 2)
        self.assertEqual(len(page2["tasks"]), 1)
        self.assertEqual({x["id"] for x in page1["tasks"] + page2["tasks"]}, {a["id"], b["id"], c["id"]})

        res = wb.search_tasks(q="不存在的关键字")
        self.assertEqual(res["total"], 0)

    def test_subtask_crud_only_in_g2(self):
        wb = make_wb()
        t = wb.submit("任务", "目标")
        # g1 阶段不可编辑
        with self.assertRaises(ValueError):
            wb.add_subtask(t["id"], {"title": "新子任务"})
        t = wb.approve(t["id"])
        subs = wb.subtasks(t["id"])
        self.assertEqual(len(subs), 3)

        detail = wb.add_subtask(t["id"], {
            "title": "补充调研", "description": "补充", "capability": "text",
            "assigned_role": "研究员", "depends_on": [subs[0]["id"]],
            "deliverable": "纪要", "acceptance": "有来源",
        })
        subs2 = detail["subtasks"]
        self.assertEqual(len(subs2), 4)
        new = [s for s in subs2 if s["title"] == "补充调研"][0]
        self.assertEqual(new["depends_on"], [subs[0]["id"]])
        plan = wb.get_task(t["id"])["plan"]
        self.assertEqual(len(plan["subtasks"]), 4)

        # 空标题 / 不存在依赖 / 依赖自身 均报错
        with self.assertRaises(ValueError):
            wb.add_subtask(t["id"], {"title": "  "})
        with self.assertRaises(ValueError):
            wb.add_subtask(t["id"], {"title": "x", "depends_on": ["no-such-id"]})
        with self.assertRaises(ValueError):
            wb.update_subtask(t["id"], new["id"], {"depends_on": [new["id"]]})

        detail = wb.update_subtask(t["id"], new["id"], {"title": "补充调研（修订）", "assigned_role": "审核员"})
        updated = [s for s in detail["subtasks"] if s["id"] == new["id"]][0]
        self.assertEqual(updated["title"], "补充调研（修订）")
        self.assertEqual(updated["assigned_role"], "审核员")

        detail = wb.delete_subtask(t["id"], subs[0]["id"])
        self.assertEqual(len(detail["subtasks"]), 3)
        # 新子任务对已删除子任务的依赖应被自动去掉
        new_after = [s for s in detail["subtasks"] if s["id"] == new["id"]][0]
        self.assertEqual(new_after["depends_on"], [])

        # 离开 g2 后不可再编辑
        t = wb.approve(t["id"])  # g2 -> g3
        with self.assertRaises(ValueError):
            wb.add_subtask(t["id"], {"title": "迟到"})

    def test_retry_subtask_success_returns_to_g4(self):
        wb = make_wb()
        t = self._to_g2(wb, "报告任务", "写报告")
        for _ in range(2):
            t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G4)
        subs = wb.subtasks(t["id"])
        target = subs[-1]
        wb.db.execute("UPDATE tasks SET status = 'blocked', error = '上次失败', result_text = '' WHERE id = ?",
                      (target["id"],))
        wb._set_task(t["id"], stage=S.STAGE_G3, status=S.STATUS_BLOCKED)
        wb._set_task(t["id"], report_json=json.dumps({"generated_at": "x", "summary": "旧", "subtasks": [],
                                                      "usage": {"attempts": 0, "tokens_in": 0, "tokens_out": 0,
                                                                "cost": 0, "est_cost": 0, "currency": "元"}},
                                                     ensure_ascii=False))
        with mock.patch.object(wb.registry, "run", return_value=AdapterResult(True, text="重试后的新结果")):
            detail = wb.retry_subtask(t["id"], target["id"])
        self.assertEqual(detail["stage"], S.STAGE_G4)
        self.assertEqual(detail["status"], S.STATUS_AWAITING)
        after = [s for s in detail["subtasks"] if s["id"] == target["id"]][0]
        self.assertEqual(after["status"], "completed")
        self.assertEqual(after["result_text"], "重试后的新结果")
        self.assertTrue(any(a.get("action") == "retry_subtask" for a in detail.get("audit") or []))
        # 报告已刷新
        report = wb.get_task(t["id"])["report"]
        self.assertTrue(any(st["result"] == "重试后的新结果" for st in report["subtasks"]))
        self.assertIn("cost", report["usage"])

    def test_retry_subtask_failure_marks_blocked(self):
        wb = make_wb()
        t = self._to_g2(wb)
        for _ in range(2):
            t = wb.approve(t["id"])
        target = wb.subtasks(t["id"])[-1]
        with mock.patch.object(wb.registry, "run", return_value=AdapterResult(False, error="HTTP 500：服务繁忙")):
            detail = wb.retry_subtask(t["id"], target["id"])
        self.assertEqual(detail["status"], S.STATUS_BLOCKED)
        self.assertIn("重试失败", detail.get("error") or "")
        after = [s for s in detail["subtasks"] if s["id"] == target["id"]][0]
        self.assertEqual(after["status"], "blocked")

    def test_retry_subtask_rejects_terminal_and_missing_dep(self):
        wb = make_wb()
        t = self._to_g2(wb)
        subs = wb.subtasks(t["id"])
        # 依赖未完成：不可重试
        dep_sub = [s for s in subs if s["depends_on"]][0]
        with self.assertRaises(ValueError):
            wb.retry_subtask(t["id"], dep_sub["id"])
        with self.assertRaises(LookupError):
            wb.retry_subtask(t["id"], "no-such-subtask")
        for _ in range(3):
            t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_COMPLETED)
        with self.assertRaises(ValueError):
            wb.retry_subtask(t["id"], subs[0]["id"])

    def test_report_markdown(self):
        wb = make_wb()
        t = self._to_g2(wb, "报告任务", "写一份报告")
        with self.assertRaises(ValueError):
            wb.report_markdown(t["id"])  # 尚无报告
        for _ in range(3):
            t = wb.approve(t["id"])
        md = wb.report_markdown(t["id"])
        self.assertTrue(md.startswith("# 报告任务"))
        self.assertIn("## 子任务结果", md)
        self.assertIn("## 用量与费用", md)
        self.assertIn("调用次数", md)
        self.assertIn("费用", md)

    def test_timeout_reminder(self):
        wb = make_wb()
        t = wb.submit("超时任务", "目标")
        self.assertEqual(t["stage"], S.STAGE_G1)
        # 默认动作为 wait：不提醒
        wb.db.setting_set("approval_template", {
            "gates": {"g1_submit_confirm": {"enabled": True, "timeout_minutes": 1, "timeout_action": "wait"}}
        })
        wb.db.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", ("2026-01-01T00:00:00", t["id"]))
        self.assertEqual(wb.check_timeouts(), 0)

        wb.db.setting_set("approval_template", {
            "gates": {"g1_submit_confirm": {"enabled": True, "timeout_minutes": 1, "timeout_action": "remind"}}
        })
        self.assertEqual(wb.check_timeouts(), 1)
        notes = wb.db.query("SELECT * FROM notifications WHERE task_id = ? AND kind = 'timeout'", (t["id"],))
        self.assertEqual(len(notes), 1)
        self.assertIn("审批超时提醒", notes[0]["title"])
        self.assertIn("等待超过 1 分钟", notes[0]["message"])
        # 不重复提醒
        self.assertEqual(wb.check_timeouts(), 0)
        # 未超时的任务不提醒
        t2 = wb.submit("新任务", "目标")
        self.assertEqual(wb.check_timeouts(), 0)
        self.assertEqual(wb.db.query("SELECT * FROM notifications WHERE task_id = ? AND kind = 'timeout'", (t2["id"],)), [])

    def test_update_provider(self):
        wb = make_wb()
        pid = wb.add_provider("自定义模型", "text", "llm",
                              base_url="https://api.example.com/v1", model="m1",
                              config={"protocol": "openai", "stream": True})
        out = wb.update_provider(pid, {"model": "m2", "config": {"protocol": "anthropic", "thinking_budget": 1024,
                                                                 "price_in_per_1k": 0.01, "price_out_per_1k": 0.02}})
        self.assertEqual(out["model"], "m2")
        self.assertEqual(out["config"]["protocol"], "anthropic")
        self.assertEqual(out["config"]["thinking_budget"], 1024)
        self.assertAlmostEqual(out["config"]["price_in_per_1k"], 0.01)
        with self.assertRaises(LookupError):
            wb.update_provider(999999, {"model": "x"})
        with self.assertRaises(ValueError):
            wb.update_provider(pid, {"name": "  "})


if __name__ == "__main__":
    unittest.main()

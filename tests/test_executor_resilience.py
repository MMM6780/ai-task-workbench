"""执行器正确性测试：依赖快照同步（P0-1）与断点续跑幂等（P0-2）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.orchestration import executor  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


class ExecutorResilienceTests(unittest.TestCase):
    def _make_chain(self, n: int = 3):
        tmp = tempfile.mkdtemp(prefix="wb_exec_")
        wb = Workbench(AppConfig(data_dir=Path(tmp) / "data"))
        t = wb.submit("链式任务", "按顺序完成三步")
        t = wb.approve(t["id"])  # g1 -> g2
        for s in wb.subtasks(t["id"]):
            wb.delete_subtask(t["id"], s["id"])
        ids = []
        for i in range(n):
            detail = wb.add_subtask(t["id"], {
                "title": f"步骤{i + 1}",
                "description": f"执行第 {i + 1} 步",
                "capability": "text",
                "assigned_role": "执行者",
                "depends_on": [ids[-1]] if ids else [],
            })
            subs = detail["subtasks"]
            ids.append([s for s in subs if s["title"] == f"步骤{i + 1}"][0]["id"])
        task = wb.get_task(t["id"])
        return wb, task, ids

    def _exec_count(self, wb, task_id: str) -> int:
        return len(wb.db.query("SELECT id FROM executions WHERE task_id = ? AND subtask_id IS NOT NULL", (task_id,)))

    def test_chain_calls_each_subtask_once(self):
        wb, task, ids = self._make_chain(3)
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        subs = {s["id"]: s for s in wb.subtasks(task["id"])}
        for sid in ids:
            self.assertEqual(subs[sid]["status"], "completed")
            self.assertTrue(subs[sid]["result_text"])
        self.assertEqual(self._exec_count(wb, task["id"]), 3)

    def test_rerun_skips_completed_subtasks(self):
        wb, task, ids = self._make_chain(3)
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        first_count = self._exec_count(wb, task["id"])
        self.assertEqual(first_count, 3)
        # 模拟第三步在崩溃前未完成：只重置它
        wb.db.execute("UPDATE tasks SET status = 'pending', result_text = NULL, error = NULL WHERE id = ?", (ids[2],))
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(self._exec_count(wb, task["id"]), first_count + 1)  # 只重跑第 3 步
        subs = {s["id"]: s for s in wb.subtasks(task["id"])}
        self.assertEqual(subs[ids[0]]["status"], "completed")
        self.assertEqual(subs[ids[1]]["status"], "completed")
        self.assertEqual(subs[ids[2]]["status"], "completed")

    def test_all_completed_rerun_calls_nothing(self):
        wb, task, ids = self._make_chain(2)
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        count = self._exec_count(wb, task["id"])
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(self._exec_count(wb, task["id"]), count)
        # 已完成结果保持不变
        subs = {s["id"]: s for s in wb.subtasks(task["id"])}
        self.assertTrue(subs[ids[0]]["result_text"])


if __name__ == "__main__":
    unittest.main()

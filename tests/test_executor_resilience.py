"""执行器正确性测试：依赖快照同步（P0-1）与断点续跑幂等（P0-2）。"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.base import AdapterResult  # noqa: E402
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


class ExecutorConcurrencyTests(unittest.TestCase):
    """依赖感知并发、调用上限与受阻恢复。"""

    def _make_parallel(self, n: int = 4):
        tmp = tempfile.mkdtemp(prefix="wb_par_")
        wb = Workbench(AppConfig(data_dir=Path(tmp) / "data"))
        t = wb.submit("并行任务", "四步互不依赖")
        t = wb.approve(t["id"])  # g1 -> g2
        for s in wb.subtasks(t["id"]):
            wb.delete_subtask(t["id"], s["id"])
        for i in range(n):
            wb.add_subtask(t["id"], {"title": f"并行{i + 1}", "description": f"第 {i + 1} 步",
                                     "capability": "text", "assigned_role": "执行者"})
        # 直接把任务放到执行阶段：本组测试只考察执行器，不走审批推进
        wb._set_task(t["id"], stage=S.STAGE_EXECUTING, status=S.STATUS_RUNNING)
        return wb, wb.get_task(t["id"])

    def test_parallel_respects_concurrency(self):
        wb, task = self._make_parallel(4)
        wb.db.setting_set("execution", {"concurrency": 2, "max_attempts": 3, "max_calls_per_task": 40})
        lock = threading.Lock()
        stats = {"active": 0, "peak": 0, "calls": 0}
        orig_run = wb.registry.run

        def spy(capability, request, task_id, subtask_id=None, attempt=1):
            with lock:
                stats["active"] += 1
                stats["peak"] = max(stats["peak"], stats["active"])
                stats["calls"] += 1
            try:
                time.sleep(0.05)
                return orig_run(capability, request, task_id, subtask_id, attempt)
            finally:
                with lock:
                    stats["active"] -= 1

        wb.registry.run = spy
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(stats["calls"], 4)
        self.assertGreaterEqual(stats["peak"], 2)  # 确实并行了
        self.assertLessEqual(stats["peak"], 2)     # 且不超并发度
        for s in wb.subtasks(task["id"]):
            self.assertEqual(s["status"], "completed")

    def test_serial_when_concurrency_one(self):
        wb, task = self._make_parallel(3)
        wb.db.setting_set("execution", {"concurrency": 1, "max_attempts": 3, "max_calls_per_task": 40})
        lock = threading.Lock()
        stats = {"active": 0, "peak": 0}
        orig_run = wb.registry.run

        def spy(capability, request, task_id, subtask_id=None, attempt=1):
            with lock:
                stats["active"] += 1
                stats["peak"] = max(stats["peak"], stats["active"])
            try:
                time.sleep(0.02)
                return orig_run(capability, request, task_id, subtask_id, attempt)
            finally:
                with lock:
                    stats["active"] -= 1

        wb.registry.run = spy
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(stats["peak"], 1)

    def test_call_limit_blocks_instead_of_looping(self):
        wb, task = self._make_parallel(3)
        wb.db.setting_set("execution", {"concurrency": 1, "max_attempts": 3, "max_calls_per_task": 2})
        # 第 2 个子任务永远失败且可重试，验证总调用上限能止损
        orig_run = wb.registry.run

        def flaky(capability, request, task_id, subtask_id=None, attempt=1):
            subs = wb.subtasks(task["id"])
            if subtask_id == subs[1]["id"]:
                return AdapterResult(False, error="模拟持续失败")
            return orig_run(capability, request, task_id, subtask_id, attempt)

        wb.registry.run = flaky
        outcome = executor.execute_task(wb.registry, wb.db, wb.config, task)
        self.assertFalse(outcome["ok"])
        self.assertIn("总调用上限", outcome["error"])
        root = wb.get_task(task["id"])
        self.assertEqual(root["status"], S.STATUS_BLOCKED)
        calls = wb.db.query_one("SELECT COUNT(*) AS n FROM executions WHERE task_id = ?", (task["id"],))["n"]
        self.assertLessEqual(calls, 3)  # 第 1 步成功 1 次 + 第 2 步失败 2 次后触发上限

    def test_resume_blocked_task_continues(self):
        wb, task = self._make_parallel(2)
        wb.db.setting_set("execution", {"concurrency": 1, "max_attempts": 1, "max_calls_per_task": 40})
        orig_run = wb.registry.run
        fail_once = {"done": False}

        def flaky(capability, request, task_id, subtask_id=None, attempt=1):
            subs = wb.subtasks(task["id"])
            if subtask_id == subs[0]["id"] and not fail_once["done"]:
                fail_once["done"] = True
                return AdapterResult(False, error="模拟一次性失败")
            return orig_run(capability, request, task_id, subtask_id, attempt)

        wb.registry.run = flaky
        wb._set_task(task["id"], stage=S.STAGE_EXECUTING, status=S.STATUS_RUNNING)
        wb._drive(task["id"])
        root = wb.get_task(task["id"])
        self.assertEqual(root["status"], S.STATUS_BLOCKED)
        # 继续执行：失败子任务重置后重跑，全部完成进入第④关
        wb.resume_task(task["id"])
        root = wb.get_task(task["id"])
        self.assertEqual(root["stage"], S.STAGE_G4)
        for s in wb.subtasks(task["id"]):
            self.assertEqual(s["status"], "completed")

    def test_recover_interrupted_executing_task(self):
        wb, task = self._make_parallel(2)
        # 模拟上次意外退出：停在 executing，第一步已完成，第二步 pending
        subs = wb.subtasks(task["id"])
        wb.db.execute("UPDATE tasks SET status = 'completed', result_text = '已完成的第一步' WHERE id = ?", (subs[0]["id"],))
        wb._set_task(task["id"], stage=S.STAGE_EXECUTING, status=S.STATUS_RUNNING)
        # 新实例启动时应自动续跑（用同一数据目录重建 Workbench）
        wb2 = Workbench(AppConfig(data_dir=wb.config.data_dir))
        root = wb2.get_task(task["id"])
        self.assertEqual(root["stage"], S.STAGE_G4)
        for s in wb2.subtasks(task["id"]):
            self.assertEqual(s["status"], "completed")

    def test_recover_skips_paused(self):
        wb, task = self._make_parallel(1)
        wb._set_task(task["id"], stage=S.STAGE_EXECUTING, status=S.STATUS_PAUSED, paused=1)
        wb2 = Workbench(AppConfig(data_dir=wb.config.data_dir))
        root = wb2.get_task(task["id"])
        self.assertEqual(root["stage"], S.STAGE_EXECUTING)
        self.assertTrue(root["paused"])


if __name__ == "__main__":
    unittest.main()

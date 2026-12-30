"""Phase 1：用量与费用聚合、CSV 导出、预算闸门测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services import usage as U  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_usage_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class UsageAndBudgetTests(unittest.TestCase):
    def _insert_exec(self, wb, task_id: str, *, provider_id: int | None, provider_name: str,
                     tin: int, tout: int, cost: float, started: str, status: str = "success"):
        wb.db.execute(
            "INSERT INTO executions (task_id, subtask_id, capability, provider_id, provider_name, attempt, status,"
            " latency_ms, tokens_in, tokens_out, cost, currency, started_at, finished_at)"
            " VALUES (?, 'st1', 'text', ?, ?, 1, ?, 100, ?, ?, ?, '元', ?, ?)",
            (task_id, provider_id, provider_name, status, tin, tout, cost, started, started),
        )

    def test_usage_summary_groups_and_csv(self):
        wb = make_wb()
        t1 = wb.submit("任务一", "目标一")
        t2 = wb.submit("任务二", "目标二")
        base = U.usage_summary(wb.db, group_by="task")["totals"]
        self._insert_exec(wb, t1["id"], provider_id=9001, provider_name="A", tin=100, tout=50, cost=0.01,
                          started="2026-01-01T10:00:00")
        self._insert_exec(wb, t1["id"], provider_id=9001, provider_name="A", tin=200, tout=60, cost=0.02,
                          started="2026-01-01T11:00:00")
        self._insert_exec(wb, t2["id"], provider_id=9002, provider_name="B", tin=300, tout=70, cost=0.03,
                          started="2026-01-02T09:00:00")
        self._insert_exec(wb, t2["id"], provider_id=9002, provider_name="B", tin=0, tout=0, cost=0.0,
                          started="2026-01-02T09:05:00", status="failed")

        by_task = U.usage_summary(wb.db, group_by="task")
        totals = by_task["totals"]
        self.assertEqual(totals["attempts"] - base["attempts"], 4)
        self.assertEqual(totals["successes"] - base["successes"], 3)
        self.assertEqual(totals["failures"] - base["failures"], 1)
        self.assertEqual(totals["tokens_in"] - base["tokens_in"], 600)
        self.assertEqual(totals["tokens_out"] - base["tokens_out"], 180)
        self.assertAlmostEqual(totals["cost"] - base["cost"], 0.06, places=6)
        rows = {r["key"]: r for r in by_task["items"]}
        self.assertGreaterEqual(rows[t1["id"]]["attempts"], 2)
        self.assertGreaterEqual(rows[t1["id"]]["cost"], 0.03 - 1e-9)
        self.assertGreaterEqual(rows[t1["id"]]["tokens_in"], 300)
        self.assertIn(t1["title"], rows[t1["id"]]["label"])

        only_t1 = U.usage_summary(wb.db, group_by="provider", task_id=t1["id"])
        labels_t1 = {r["label"]: r for r in only_t1["items"]}
        self.assertEqual(labels_t1["A"]["attempts"], 2)
        self.assertEqual(labels_t1["A"]["tokens_out"], 110)
        self.assertAlmostEqual(labels_t1["A"]["cost"], 0.03, places=6)

        only_t2 = U.usage_summary(wb.db, group_by="provider", task_id=t2["id"])
        labels_t2 = {r["label"]: r for r in only_t2["items"]}
        self.assertEqual(labels_t2["B"]["attempts"], 2)
        self.assertEqual(labels_t2["B"]["tokens_in"], 300)
        self.assertEqual(labels_t2["B"]["tokens_out"], 70)
        self.assertEqual(labels_t2["B"]["failures"], 1)
        self.assertAlmostEqual(labels_t2["B"]["cost"], 0.03, places=6)

        by_provider = U.usage_summary(wb.db, group_by="provider")
        labels = {r["label"]: r for r in by_provider["items"]}
        self.assertIn("A", labels)
        self.assertIn("B", labels)

        by_key = U.usage_summary(wb.db, group_by="key")
        self.assertTrue(any(r["label"] == "未关联密钥" for r in by_key["items"]))

        by_day = U.usage_summary(wb.db, group_by="day")
        days = {r["key"]: r for r in by_day["items"]}
        self.assertGreaterEqual(days["2026-01-01"]["attempts"], 2)
        self.assertGreaterEqual(days["2026-01-02"]["attempts"], 2)

        ranged = U.usage_summary(wb.db, group_by="task", start="2026-01-02", end="2026-01-02")
        self.assertGreaterEqual(ranged["totals"]["attempts"], 2)
        self.assertGreaterEqual(ranged["totals"]["cost"], 0.03 - 1e-9)
        # 区间过滤：任务一在 1 月 1 日的记录不应出现
        self.assertNotIn(t1["id"], {r["key"] for r in ranged["items"]})

        only_t1_p = U.usage_summary(wb.db, group_by="provider", task_id=t1["id"])
        self.assertIn("A", [r["label"] for r in only_t1_p["items"]])
        # 任务二的提供方 B 不应出现在任务一的汇总里
        self.assertNotIn("B", [r["label"] for r in only_t1_p["items"]])

        with self.assertRaises(ValueError):
            U.usage_summary(wb.db, group_by="bogus")

        csv_text = U.usage_csv(by_task)
        lines = csv_text.strip().splitlines()
        self.assertTrue(lines[0].startswith("分组"))
        # 表头 + 2 个分组 + 合计行
        self.assertEqual(len(lines), 1 + len(by_task["items"]) + 1)

    def test_task_usage_and_cost_calc(self):
        wb = make_wb()
        t = wb.submit("任务", "目标")
        before = U.task_usage(wb.db, t["id"])
        self._insert_exec(wb, t["id"], provider_id=1, provider_name="A", tin=1000, tout=500, cost=0.5,
                          started="2026-01-01T10:00:00")
        tu = U.task_usage(wb.db, t["id"])
        self.assertEqual(tu["attempts"] - before["attempts"], 1)
        self.assertEqual(tu["tokens_in"] - before["tokens_in"], 1000)
        self.assertEqual(tu["tokens_out"] - before["tokens_out"], 500)
        self.assertAlmostEqual(tu["cost"] - before["cost"], 0.5, places=6)
        self.assertEqual(tu["currency"], "元")
        self.assertAlmostEqual(U.calc_cost(1000, 500, 0.01, 0.02), 0.02)
        self.assertEqual(U.calc_cost(0, 0, 1.0, 1.0), 0.0)

    def test_budget_gate_blocks_approve_then_passes(self):
        wb = make_wb()
        t = wb.submit("预算任务", "做一个需要花钱的任务")
        t = wb.approve(t["id"])  # G1 -> G2
        t = wb.approve(t["id"])  # G2 -> G3
        self.assertEqual(t["stage"], S.STAGE_G3)
        # 设一个极低的预算上限，并保证单价非零使预估 > 0
        wb.db.setting_set("pricing", {
            "est_tokens_in": 1000, "est_tokens_out": 500,
            "price_in_per_1k": 0.01, "price_out_per_1k": 0.02,
            "budget_limit_per_task": 0.0001,
        })
        out = wb.approve(t["id"], "确认预算")
        self.assertTrue(out.get("budget_blocked"))
        detail = wb.task_detail(t["id"])
        self.assertEqual(detail["stage"], S.STAGE_G2)
        self.assertEqual(detail["status"], S.STATUS_AWAITING)
        self.assertIn("预算闸门", detail["feedback"])
        self.assertTrue(any(a.get("action") == "budget_blocked" for a in detail.get("audit") or []))

        # 放开预算后可以正常通过
        wb.db.setting_set("pricing", {
            "est_tokens_in": 1000, "est_tokens_out": 500,
            "price_in_per_1k": 0.01, "price_out_per_1k": 0.02,
            "budget_limit_per_task": 100000.0,
        })
        t = wb.approve(t["id"], "确认预算")  # G2 -> G3
        self.assertEqual(t["stage"], S.STAGE_G3)
        t = wb.approve(t["id"], "确认预算")  # G3 -> G4
        self.assertEqual(t["stage"], S.STAGE_G4)
        self.assertFalse(t.get("budget_blocked"))

    def test_budget_zero_means_unlimited(self):
        wb = make_wb()
        t = wb.submit("预算任务", "目标")
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        wb.db.setting_set("pricing", {
            "est_tokens_in": 1000, "est_tokens_out": 500,
            "price_in_per_1k": 0.01, "price_out_per_1k": 0.02,
            "budget_limit_per_task": 0.0,
        })
        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G4)


if __name__ == "__main__":
    unittest.main()

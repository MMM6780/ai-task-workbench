"""执行策略测试：默认值、设置覆盖、范围收敛、保存校验与接口往返。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402
from workbench.services.execution_policy import DEFAULTS, execution_policy, save_execution_policy  # noqa: E402


class ExecutionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wb_policy_")
        self.wb = Workbench(AppConfig(data_dir=Path(self.tmp) / "data"))

    def test_defaults_match_config(self):
        p = execution_policy(self.wb.db, self.wb.config)
        self.assertEqual(p["concurrency"], self.wb.config.execution_concurrency)
        self.assertEqual(p["max_attempts"], self.wb.config.max_attempts)
        self.assertEqual(p["max_calls_per_task"], self.wb.config.max_calls_per_task)
        self.assertEqual(DEFAULTS["concurrency"], 2)
        self.assertEqual(DEFAULTS["max_calls_per_task"], 40)

    def test_setting_overrides_config(self):
        self.wb.db.setting_set("execution", {"concurrency": 4, "max_attempts": 5, "max_calls_per_task": 100})
        p = execution_policy(self.wb.db, self.wb.config)
        self.assertEqual((p["concurrency"], p["max_attempts"], p["max_calls_per_task"]), (4, 5, 100))

    def test_clamp_out_of_range(self):
        self.wb.db.setting_set("execution", {"concurrency": 99, "max_attempts": -2, "max_calls_per_task": 9999})
        p = execution_policy(self.wb.db, self.wb.config)
        self.assertEqual(p["concurrency"], 8)
        self.assertEqual(p["max_attempts"], 1)
        self.assertEqual(p["max_calls_per_task"], 500)

    def test_save_partial_and_validation(self):
        saved = save_execution_policy(self.wb.db, {"concurrency": 3})
        self.assertEqual(saved["concurrency"], 3)
        self.assertEqual(saved["max_attempts"], DEFAULTS["max_attempts"])
        with self.assertRaises(ValueError):
            save_execution_policy(self.wb.db, {"concurrency": 0})
        with self.assertRaises(ValueError):
            save_execution_policy(self.wb.db, {"max_attempts": "abc"})
        with self.assertRaises(ValueError):
            save_execution_policy(self.wb.db, {"max_calls_per_task": 501})

    def test_engine_set_updates_runtime_config(self):
        saved = self.wb.set_execution_policy({"concurrency": 4, "max_attempts": 2, "max_calls_per_task": 10})
        self.assertEqual(saved["concurrency"], 4)
        self.assertEqual(self.wb.config.execution_concurrency, 4)
        self.assertEqual(self.wb.config.max_attempts, 2)
        self.assertEqual(self.wb.config.max_calls_per_task, 10)
        self.assertEqual(self.wb.get_execution_policy()["concurrency"], 4)

    def test_settings_default_written_on_init(self):
        self.assertEqual(self.wb.db.setting_get("execution", None), DEFAULTS)


if __name__ == "__main__":
    unittest.main()

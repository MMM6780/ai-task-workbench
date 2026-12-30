"""启动预检：数据目录不可写时给出可操作的中文提示（低完整性标签场景）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench import server  # noqa: E402
from workbench.config import AppConfig  # noqa: E402


class StartupPrecheckTests(unittest.TestCase):
    def test_writable_dir_ok(self):
        d = Path(tempfile.mkdtemp(prefix="wb_start_ok_"))
        ok, why = server._data_dir_writable(d)
        self.assertTrue(ok)
        self.assertEqual(why, "")

    def test_unwritable_path_detected(self):
        missing = Path(tempfile.mkdtemp(prefix="wb_start_bad_")) / "not-a-dir" / "sub"
        ok, why = server._data_dir_writable(missing)
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_run_shows_hint_and_returns(self):
        d = Path(tempfile.mkdtemp(prefix="wb_start_run_"))
        cfg = AppConfig(data_dir=d)
        shown: list[str] = []
        with mock.patch.object(server, "show_error", side_effect=shown.append), mock.patch.object(
            server, "_data_dir_writable", return_value=(False, "PermissionError：拒绝访问")
        ), mock.patch.object(server, "acquire_single_instance") as acq:
            server.run(cfg, open_browser=False)
        acq.assert_not_called()
        self.assertEqual(len(shown), 1)
        self.assertIn("数据目录不可写", shown[0])
        self.assertIn("setintegritylevel", shown[0])


if __name__ == "__main__":
    unittest.main()

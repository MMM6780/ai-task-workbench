"""日志配置测试：文件按 2MB 轮转保留 5 份；级别由 WORKBENCH_LOG_LEVEL 控制。"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench import desktop  # noqa: E402
from workbench.config import AppConfig  # noqa: E402


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_log_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = logging.getLogger()
        self._old_handlers = list(self.root.handlers)
        self._old_level = self.root.level
        self.addCleanup(self._restore)

    def _restore(self):
        for h in list(self.root.handlers):
            self.root.removeHandler(h)
            try:
                h.close()
            except Exception:
                pass
        for h in self._old_handlers:
            self.root.addHandler(h)
        self.root.setLevel(self._old_level)

    def test_rotating_file_handler_and_level(self):
        cfg = AppConfig(data_dir=self.tmp)
        with mock.patch.dict(os.environ, {"WORKBENCH_LOG_LEVEL": "DEBUG"}):
            desktop.setup_logging(cfg)
        file_handlers = [h for h in self.root.handlers if isinstance(h, RotatingFileHandler)]
        self.assertEqual(len(file_handlers), 1)
        fh = file_handlers[0]
        self.assertEqual(fh.maxBytes, desktop.LOG_MAX_BYTES)
        self.assertEqual(fh.backupCount, desktop.LOG_BACKUP_COUNT)
        self.assertEqual(desktop.LOG_MAX_BYTES, 2 * 1024 * 1024)
        self.assertEqual(desktop.LOG_BACKUP_COUNT, 5)
        self.assertEqual(Path(fh.baseFilename), cfg.log_dir / "workbench.log")
        self.assertEqual(self.root.level, logging.DEBUG)
        self.assertTrue(cfg.log_dir.exists())

    def test_default_level_info(self):
        cfg = AppConfig(data_dir=self.tmp)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WORKBENCH_LOG_LEVEL", None)
            desktop.setup_logging(cfg)
        self.assertEqual(self.root.level, logging.INFO)

    def test_invalid_level_falls_back_to_info(self):
        cfg = AppConfig(data_dir=self.tmp)
        with mock.patch.dict(os.environ, {"WORKBENCH_LOG_LEVEL": "NOT-A-LEVEL"}):
            desktop.setup_logging(cfg)
        self.assertEqual(self.root.level, logging.INFO)


if __name__ == "__main__":
    unittest.main()

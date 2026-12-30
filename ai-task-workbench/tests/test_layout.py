"""数据目录 v2 布局测试：目录骨架、旧版平铺迁移、回滚、工作区接口与任务归属。"""
from __future__ import annotations

import json
import base64
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api.router import build_router  # noqa: E402
from workbench.api.http import ApiError  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.db.database import Database  # noqa: E402
from workbench.services import layout  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_layout_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _wb(self) -> Workbench:
        return Workbench(AppConfig(data_dir=self.tmp / "data", sync_execution=True))

    def test_fresh_workbench_creates_v2_tree(self):
        wb = self._wb()
        root = Path(wb.config.data_dir)
        for rel in ("config", "data", "secrets", "workspaces", "teams", "skills", "plugins",
                    "artifacts", "logs", "logs/audit", "logs/sessions", "backups", "cache",
                    "runtime", "app-window"):
            self.assertTrue((root / rel).is_dir(), rel)
        self.assertTrue((root / "data" / "workbench.db").exists())
        self.assertTrue((root / "data" / "migrations" / "007_workspace.sql").exists())
        info = json.loads((root / "config" / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual(info["layout_version"], 2)
        self.assertFalse(info["migrated_from_legacy"])
        ws = root / "workspaces" / "default"
        self.assertTrue((ws / "workspace.json").exists())
        for sub in ("memory", "attachments", "plans", "tasks", "outputs"):
            self.assertTrue((ws / sub).is_dir(), sub)
        meta = json.loads((ws / "workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["id"], "default")
        self.assertEqual(meta["name"], "默认工作区")

    def test_legacy_flat_data_is_backed_up_and_migrated(self):
        root = self.tmp / "data"
        root.mkdir(parents=True)
        # 模拟旧版平铺布局：db + master.key + port.txt 都在 data_dir 根下
        old_cfg = AppConfig(data_dir=self.tmp / "seed")
        old_wb = Workbench(old_cfg)
        shutil.copy2(old_wb.config.db_path, root / "workbench.db")
        (root / "master.key").write_bytes(base64.b64encode(b"k" * 32))
        (root / "port.txt").write_text("8766", encoding="utf-8")

        wb = Workbench(AppConfig(data_dir=root, sync_execution=True))
        self.assertFalse((root / "workbench.db").exists())
        self.assertFalse((root / "master.key").exists())
        self.assertFalse((root / "port.txt").exists())
        self.assertTrue((root / "data" / "workbench.db").exists())
        self.assertTrue((root / "data" / "master.key").exists())
        self.assertEqual((root / "runtime" / "port.txt").read_text(encoding="utf-8"), "8766")
        info = json.loads((root / "config" / "layout.json").read_text(encoding="utf-8"))
        self.assertTrue(info["migrated_from_legacy"])
        backup = root / "backups" / info["pre_migration_backup"]
        self.assertTrue(backup.exists())
        with zipfile.ZipFile(backup) as zf:
            self.assertEqual(sorted(zf.namelist()), ["master.key", "port.txt", "workbench.db"])
        # 迁移后数据库可用
        self.assertTrue(wb.db.query_one("SELECT name FROM sqlite_master WHERE name='tasks'"))
        self.assertIsNotNone(wb.db.query_one("PRAGMA table_info(tasks)"))

    def test_migration_failure_rolls_back_files(self):
        root = self.tmp / "data"
        root.mkdir(parents=True)
        (root / "workbench.db").write_bytes(b"legacy-db")
        (root / "master.key").write_bytes(b"legacy-key")
        cfg = AppConfig(data_dir=root)
        with mock.patch.object(layout, "_sync_migrations", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                layout.migrate_layout(cfg)
        self.assertTrue((root / "workbench.db").exists())
        self.assertTrue((root / "master.key").exists())
        self.assertFalse((root / "data" / "workbench.db").exists())
        self.assertFalse((root / "config" / "layout.json").exists())
        self.assertEqual(list((root / "backups").glob("pre-v0.2-*.zip")), [])

    def test_workspace_api_and_task_filter(self):
        wb = self._wb()
        router = build_router(wb)
        status, data = router.dispatch("GET", "/api/workspaces")
        self.assertEqual(status, 200)
        self.assertEqual([w["id"] for w in data["workspaces"]], ["default"])
        self.assertEqual(data["active"], "default")

        status, data = router.dispatch("POST", "/api/workspaces", body={"name": "EDA 设计", "id": "eda"})
        self.assertEqual(status, 200)
        self.assertEqual(data["workspace"]["id"], "eda")
        self.assertTrue((Path(wb.config.data_dir) / "workspaces" / "eda" / "workspace.json").exists())

        status, _ = router.dispatch("POST", "/api/workspaces/select", body={"id": "eda"})
        self.assertEqual(status, 200)
        state = json.loads(wb.config.ui_state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["active_workspace"], "eda")
        status, data = router.dispatch("GET", "/api/workspaces")
        self.assertEqual(data["active"], "eda")

        status, data = router.dispatch("POST", "/api/tasks",
                                       body={"title": "EDA 任务", "description": "画个板子", "workspace_id": "eda"})
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["workspace_id"], "eda")
        router.dispatch("POST", "/api/tasks", body={"title": "默认任务", "description": "写个文档"})

        _, data = router.dispatch("GET", "/api/tasks", query={"workspace": "eda"})
        self.assertEqual([t["title"] for t in data["tasks"]], ["EDA 任务"])
        _, data = router.dispatch("GET", "/api/tasks", query={"workspace": "default"})
        self.assertEqual([t["title"] for t in data["tasks"]], ["默认任务"])
        _, data = router.dispatch("GET", "/api/tasks")
        self.assertEqual(data["total"], 2)

        with self.assertRaises(ApiError) as ctx:
            router.dispatch("POST", "/api/tasks",
                            body={"title": "x", "description": "y", "workspace_id": "nope"})
        self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(ApiError) as ctx:
            router.dispatch("POST", "/api/workspaces", body={"name": "bad", "id": "../evil"})
        self.assertEqual(ctx.exception.status, 400)

    def test_ui_state_roundtrip(self):
        wb = self._wb()
        router = build_router(wb)
        status, data = router.dispatch("POST", "/api/ui-state", body={"theme": "dark", "active_workspace": "default", "evil": 1})
        self.assertEqual(status, 200)
        self.assertEqual(data["state"]["theme"], "dark")
        self.assertNotIn("evil", data["state"])
        _, data = router.dispatch("GET", "/api/ui-state")
        self.assertEqual(data["state"]["theme"], "dark")

    def test_ui_split_structure(self):
        root = Path(__file__).resolve().parents[1] / "workbench" / "ui"
        html = (root / "index.html").read_text(encoding="utf-8")
        self.assertIn('/static/css/app.css', html)
        self.assertIn('/static/js/app.js', html)
        self.assertNotIn("<style>", html)
        self.assertLess(len(html.splitlines()), 100)
        for rel in ("css/app.css", "js/app.js", "js/api.js", "js/ui.js"):
            self.assertTrue((root / rel).exists(), rel)
        self.assertIn("openPalette", (root / "js" / "app.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

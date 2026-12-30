"""schema 版本与迁移测试：新库标记最新版本；旧库自动升级并先备份；失败迁移整体回滚。"""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import re

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.db import database as dbmod  # noqa: E402
from workbench.db.database import Database, available_migrations, latest_schema_version  # noqa: E402


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_mig_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _legacy_db(self, path: Path) -> None:
        """模拟 v0.1 旧库：无 notifications 表、user_version=0，含一条任务数据。"""
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            schema = Path(dbmod.SCHEMA_PATH).read_text(encoding="utf-8")
            # 去掉新版本标记与 notifications 段，还原旧结构
            schema = re.sub(r"PRAGMA user_version\s*=\s*\d+;", "", schema)
            # 去掉 v2 新增的 executions.cost / currency 列与 v3 新增的 tasks.approval_template_json 列
            schema = "\n".join(
                line for line in schema.splitlines()
                if "cost            REAL" not in line and "currency        TEXT" not in line
                and "approval_template_json" not in line and "evidence_json" not in line
                and "template_source" not in line and "template_version" not in line
                and "template_hash" not in line and "template_meta_json" not in line
                and "workspace_id" not in line
            )
            head, _, _tail = schema.partition("-- 11. 主动通知")
            conn.executescript(head)
            conn.execute(
                "INSERT INTO tasks(id, kind, title, status, created_at, updated_at) "
                "VALUES ('t-legacy', 'requirement', '旧任务', 'completed', '2026-01-01', '2026-01-01')"
            )
            conn.commit()
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            assert version == 0, version
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert "notifications" not in tables
        finally:
            conn.close()

    def test_fresh_db_is_latest(self):
        path = self.tmp / "fresh.db"
        db = Database(path)
        db.init_schema()
        self.assertEqual(db.schema_version(), latest_schema_version())
        self.assertGreaterEqual(latest_schema_version(), 1)
        self.assertIsNotNone(db.query_one("SELECT name FROM sqlite_master WHERE name='notifications'"))
        self.assertEqual(available_migrations(), sorted(available_migrations(), key=lambda x: x[0]))

    def test_legacy_db_upgrades_and_backs_up(self):
        path = self.tmp / "legacy.db"
        self._legacy_db(path)
        db = Database(path)
        db.init_schema()
        self.assertEqual(db.schema_version(), latest_schema_version())
        row = db.query_one("SELECT title FROM tasks WHERE id = 't-legacy'")
        self.assertEqual(row["title"], "旧任务")
        self.assertIsNotNone(db.query_one("SELECT name FROM sqlite_master WHERE name='notifications'"))
        backup = path.with_name("legacy.db.bak-v0")
        self.assertTrue(backup.exists())
        # 备份文件是旧结构（无 notifications），且保留旧数据
        bconn = sqlite3.connect(str(backup))
        try:
            names = {r[0] for r in bconn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("notifications", names)
            self.assertEqual(bconn.execute("SELECT title FROM tasks WHERE id='t-legacy'").fetchone()[0], "旧任务")
        finally:
            bconn.close()
        # 再次打开不重复迁移、不覆盖备份
        mtime = backup.stat().st_mtime_ns
        Database(path).init_schema()
        self.assertEqual(backup.stat().st_mtime_ns, mtime)

    def test_failed_migration_rolls_back(self):
        mig_dir = self.tmp / "migrations"
        mig_dir.mkdir()
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "001_notifications.sql", mig_dir / "001_notifications.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "002_execution_cost.sql", mig_dir / "002_execution_cost.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "003_task_approval_template.sql", mig_dir / "003_task_approval_template.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "004_knowledge.sql", mig_dir / "004_knowledge.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "005_evidence.sql", mig_dir / "005_evidence.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "006_team_template.sql", mig_dir / "006_team_template.sql")
        shutil.copy(Path(dbmod.MIGRATIONS_DIR) / "007_workspace.sql", mig_dir / "007_workspace.sql")
        (mig_dir / "008_broken.sql").write_text(
            "CREATE TABLE should_rollback (id INTEGER);\nTHIS IS NOT SQL;", encoding="utf-8"
        )
        path = self.tmp / "broken.db"
        with mock.patch.object(dbmod, "MIGRATIONS_DIR", mig_dir):
            db = Database(path)
            with self.assertRaises(sqlite3.Error):
                db.init_schema()
            with db.read() as conn:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                rolled = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='should_rollback'"
                ).fetchone()
            # 001–007 已提交到 7；008 失败回滚，不留半截表，版本停在 7
            self.assertEqual(version, 7)
            self.assertIsNone(rolled)


if __name__ == "__main__":
    unittest.main()

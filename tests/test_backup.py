"""备份/恢复测试：导出→清库→导入后数据完整；密钥不进备份；坏包/缺表/未来版本被拒且不改动当前库。"""
from __future__ import annotations

import io
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.db.database import Database, latest_schema_version  # noqa: E402
from workbench.services import backup  # noqa: E402
from workbench.services.backup import BackupError  # noqa: E402


def _make_zip(db_bytes: bytes, meta: dict | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if db_bytes is not None:
            zf.writestr(backup.BACKUP_DB_NAME, db_bytes)
        if meta is not None:
            zf.writestr(backup.BACKUP_META_NAME, json.dumps(meta))
    return buf.getvalue()


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_backup_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(self.tmp / "workbench.db")
        self.db.init_schema()
        with self.db.tx() as conn:
            conn.execute("INSERT INTO providers(id, name, capability, adapter, base_url, model, created_at) "
                         "VALUES (1, 'DeepSeek', 'general', 'deepseek_chat', 'https://api.deepseek.com/v1', 'deepseek-chat', '2026-01-01')")
            conn.execute("INSERT INTO api_keys(provider_id, label, ciphertext, hint, created_at) "
                         "VALUES (1, '主密钥', 'SECRET-CIPHERTEXT', '****aaaa', '2026-01-01')")
            conn.execute("INSERT INTO tasks(id, kind, title, description, status, created_at, updated_at) "
                         "VALUES ('t-1', 'requirement', '备份任务', '说明', 'completed', '2026-01-01', '2026-01-01')")
            conn.execute("INSERT INTO approvals(task_id, gate, stage, action, opinion, operator, created_at) "
                         "VALUES ('t-1', 'g1', 'intent_confirm', 'approve', '同意', 'boss', '2026-01-02')")
            conn.execute("INSERT INTO audit_log(ts, actor, action, entity_type, entity_id, detail_json) "
                         "VALUES ('2026-01-02', 'boss', 'test', 'task', 't-1', '{}')")

    def _counts(self) -> dict:
        out = {}
        for t in ("tasks", "approvals", "audit_log", "api_keys"):
            out[t] = self.db.query_one(f"SELECT COUNT(*) AS c FROM {t}")["c"]
        return out

    def test_export_then_restore_roundtrip(self):
        filename, content = backup.export_backup(self.db)
        self.assertTrue(filename.startswith("workbench-backup-") and filename.endswith(".zip"))
        zf = zipfile.ZipFile(io.BytesIO(content))
        self.assertEqual(set(zf.namelist()), {backup.BACKUP_DB_NAME, backup.BACKUP_META_NAME})
        meta = json.loads(zf.read(backup.BACKUP_META_NAME))
        self.assertEqual(meta["format"], backup.BACKUP_FORMAT)
        self.assertEqual(meta["schema_version"], latest_schema_version())
        # 备份包内的数据库已剔除 api_keys，但保留其它数据
        zdb = self.tmp / "peek.db"
        zdb.write_bytes(zf.read(backup.BACKUP_DB_NAME))
        c = sqlite3.connect(str(zdb))
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT title FROM tasks WHERE id='t-1'").fetchone()[0], "备份任务")
        finally:
            c.close()

        # 模拟「新机器 / 清库后」：在另一个数据目录建全新库并放一条恢复前的任务，再导入备份
        target_dir = self.tmp / "restored"
        target_dir.mkdir()
        target = Database(target_dir / "workbench.db")
        target.init_schema()
        with target.tx() as conn:
            conn.execute("INSERT INTO tasks(id, kind, title, status, created_at, updated_at) "
                         "VALUES ('t-new', 'requirement', '恢复前新任务', 'running', '2026-02-01', '2026-02-01')")

        result = backup.import_backup(target, target_dir, content)
        self.assertTrue(result["ok"])
        self.assertEqual(result["schema_version"], latest_schema_version())
        counts = {t: target.query_one(f"SELECT COUNT(*) AS c FROM {t}")["c"]
                  for t in ("tasks", "approvals", "audit_log", "api_keys")}
        self.assertEqual(counts["tasks"], 1)
        self.assertEqual(counts["approvals"], 1)
        self.assertGreaterEqual(counts["audit_log"], 1)
        self.assertEqual(counts["api_keys"], 0)  # 密钥不随备份迁移
        self.assertEqual(target.query_one("SELECT title FROM tasks WHERE id='t-1'")["title"], "备份任务")
        self.assertIsNone(target.query_one("SELECT id FROM tasks WHERE id='t-new'"))
        # 安全副本保存的是恢复前的当前库（含 t-new）
        safety = Path(result["safety_backup"])
        self.assertTrue(safety.exists())
        self.assertEqual(safety.parent, target_dir / "backups")
        sc = sqlite3.connect(str(safety))
        try:
            self.assertEqual(sc.execute("SELECT title FROM tasks WHERE id='t-new'").fetchone()[0], "恢复前新任务")
        finally:
            sc.close()

    def test_invalid_backups_rejected_without_touching_current_db(self):
        _, good = backup.export_backup(self.db)
        zf = zipfile.ZipFile(io.BytesIO(good))
        good_db = zf.read(backup.BACKUP_DB_NAME)
        good_meta = json.loads(zf.read(backup.BACKUP_META_NAME))
        before = self._counts()

        bad_inputs = {
            "非 zip": b"not a zip at all",
            "缺 meta": _make_zip(good_db, None),
            "格式不支持": _make_zip(good_db, {**good_meta, "format": 999}),
        }
        # 缺必要表
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.db"
            c = sqlite3.connect(str(p))
            c.execute("CREATE TABLE tasks (id TEXT)")
            c.commit()
            c.close()
            bad_inputs["缺表"] = _make_zip(p.read_bytes(), good_meta)
        # 结构版本高于当前程序
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "future.db"
            p.write_bytes(good_db)
            c = sqlite3.connect(str(p))
            c.execute(f"PRAGMA user_version = {latest_schema_version() + 1}")
            c.commit()
            c.close()
            bad_inputs["未来版本"] = _make_zip(p.read_bytes(), good_meta)

        for name, payload in bad_inputs.items():
            with self.subTest(name=name):
                with self.assertRaises(BackupError):
                    backup.import_backup(self.db, self.tmp, payload)
                self.assertEqual(self._counts(), before)
        # 没有产生安全副本目录（失败的导入不写盘）
        self.assertFalse((self.tmp / "backups").exists())


if __name__ == "__main__":
    unittest.main()

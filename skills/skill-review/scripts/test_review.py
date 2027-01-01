#!/usr/bin/env python3
"""Exercise review.py through its CLI, in isolated temporary skill copies."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "模拟 技能"
        self.cli = root / "skill-review/scripts/review.py"
        self.cli.parent.mkdir(parents=True)
        shutil.copyfile(Path(__file__).with_name("review.py"), self.cli)
        self.notes = root / "skill-review/references/sessions.md"
        self.other = root / "product-selector/references/selection-lessons.md"
        self.original = "# 既有经验\r\n\r\n保留人工文字。\r\n".encode()
        for path in (self.notes, self.other):
            path.parent.mkdir(parents=True)
            path.write_bytes(self.original)

    def call(self, *args, ok=True):
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(self.cli), *args],
            cwd=self.cli.parent, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr or proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def save(self, event="a0000001", result="验证", case="调整顺序",
             topic="sessions", evidence="回读与预期相符", revise=False, ok=True):
        self.call(topic, "--case", case, "--event", event, "--result", result,
                  "--evidence", evidence, "--next", "逐项核对",
                  *(["--revise"] if revise else []), ok=ok)

    def test_merge_and_isolation(self):
        self.save()
        footer = "\r\n手工补充。\r\n".encode()
        self.notes.write_bytes(self.notes.read_bytes() + footer)
        self.save(case="恢复分组")
        current = self.notes.read_bytes()
        self.assertTrue(current.startswith(self.original) and current.endswith(footer))
        self.assertIn("调整顺序", current.decode())
        self.assertIn("恢复分组", current.decode())
        self.assertEqual(self.other.read_bytes(), self.original)
        self.save(topic="product-selector", case="复核型号")
        self.assertIn("复核型号", self.call("product-selector"))
        self.assertEqual(self.notes.read_bytes(), current)

    def test_retry_feedback_and_withdrawal(self):
        self.save(result="待验", evidence="尚未回读")
        pending = self.notes.read_bytes()
        self.assertIn("待验证", pending.decode())
        self.save(result="待验", evidence="尚未回读")
        self.save(ok=False)
        self.save("a0000002", revise=True, ok=False)
        self.assertEqual(self.notes.read_bytes(), pending)
        self.save(revise=True)
        confirmed = self.call("sessions")
        self.assertIn("支持 1，反例 0，待验 0", confirmed)
        self.assertIn("回读与预期相符", confirmed)
        self.assertNotIn("尚未回读", confirmed)
        self.save("a0000002")
        self.assertIn("重复验证", self.call("sessions"))
        self.save("a0000003", "撤回", evidence="回读发现顺序相反")
        withdrawn = self.call("sessions")
        self.assertIn("已撤回", withdrawn)
        self.assertIn("支持 2，反例 1，待验 0", withdrawn)
        self.save("a0000004")
        self.assertNotIn("重复验证", self.call("sessions"))

    def test_text_correction_requires_revision(self):
        self.save()
        original = self.notes.read_bytes()
        self.save(evidence="再次核对排序", ok=False)
        self.assertEqual(self.notes.read_bytes(), original)
        self.save(evidence="再次核对排序", revise=True)
        updated = self.call("sessions")
        self.assertIn("再次核对排序", updated)
        self.assertIn("支持 1，反例 0，待验 0", updated)

    def test_pending_does_not_replace_verified_or_withdrawn_evidence(self):
        self.save()
        self.save("a0000002", "待验", evidence="新条件未复现")
        current = self.call("sessions")
        self.assertIn("已验证", current)
        self.assertIn("回读与预期相符", current)
        self.assertIn("新条件未复现", current)
        self.save("a0000002", "待验", evidence="等待另一项核对", revise=True)
        updated = self.call("sessions")
        self.assertIn("已验证", updated)
        self.assertIn("等待另一项核对", updated)
        self.assertIn("支持 1，反例 0，待验 1", updated)
        self.save("a0000003", "撤回", evidence="测试出现反例")
        self.save("a0000004", "待验", evidence="复查尚未完成")
        current = self.call("sessions")
        self.assertIn("已撤回", current)
        self.assertIn("测试出现反例", current)
        self.assertIn("复查尚未完成", current)

    def test_reject_invalid_or_damaged_input(self):
        self.save(event="bad", ok=False)
        self.call("sessions", "--case", "缺少字段", ok=False)
        for evidence in ("两行\n文本", "https://example.invalid/", "密码=样本",
                         "检查 /tmp/example", "C:/example", "[链接](example.invalid)"):
            self.save(evidence=evidence, ok=False)
        self.assertEqual(self.notes.read_bytes(), self.original)
        self.save()
        damaged = self.notes.read_bytes().split("回读与预期相符".encode())[0]
        self.notes.write_bytes(damaged)
        self.save("a0000002", ok=False)
        self.assertEqual(self.notes.read_bytes(), damaged)

    def test_parallel_updates(self):
        events = [f"b{i:07x}" for i in range(8)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.save, events + events[:2]))
        output = self.call("sessions")
        self.assertIn("支持 8，反例 0，待验 0", output)
        self.assertEqual(output.count("调整顺序"), 1)

    def test_windows_busy_retry_and_edit_conflict(self):
        replace = runpy.run_path(str(self.cli))["replace_checked"]
        tmp = self.notes.with_suffix(".tmp")
        tmp.write_bytes(b"new")
        busy = PermissionError("busy")
        busy.winerror = 5
        with patch("os.replace", side_effect=[busy, None]) as move:
            replace(tmp, self.notes, self.original)
            self.assertEqual(move.call_count, 2)
        with patch("os.replace", side_effect=busy) as move, patch(
                "time.sleep", side_effect=lambda _: self.notes.write_bytes(b"manual change")):
            with self.assertRaisesRegex(ValueError, "其他修改"):
                replace(tmp, self.notes, self.original)
            self.assertEqual(move.call_count, 1)
        self.assertEqual(self.notes.read_bytes(), b"manual change")
        with patch("os.replace", side_effect=busy) as move, patch("time.sleep"):
            with self.assertRaises(PermissionError):
                replace(tmp, self.notes, b"manual change")
            self.assertEqual(move.call_count, 6)
        with patch("os.replace", side_effect=FileNotFoundError()) as move:
            with self.assertRaises(FileNotFoundError):
                replace(tmp, self.notes, b"manual change")
            self.assertEqual(move.call_count, 1)

    def test_window_does_not_count_an_expired_correction_as_new(self):
        self.save("c0000000", "撤回")
        for i in range(1, 33):
            self.save(f"c{i:07x}")
        current = self.call("sessions")
        self.assertIn("支持 32，反例 0，待验 0", current)
        self.assertNotIn("c0000000", current)
        self.save("c0000000", revise=True, ok=False)
        self.assertEqual(self.call("sessions"), current)


if __name__ == "__main__":
    unittest.main()

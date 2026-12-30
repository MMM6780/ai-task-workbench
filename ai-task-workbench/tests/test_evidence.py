"""Phase 3.3：证据链落库（EDA 写入回读校验、DRC/报告输出证据 → executions 与子任务结果）。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.base import AdapterRequest  # noqa: E402
from workbench.adapters.eda import EDAAdapter  # noqa: E402
from workbench.adapters.registry import Registry  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402

WRITE_ARGS = ["-c", "print('saved ok')"]
VERIFY_ARGS = ["-c", "print('{\"ok\": true, \"nets\": 3}')"]
VERIFY_FAIL_ARGS = ["-c", "import sys; print('mismatch: net count 2 != 3'); sys.exit(3)"]
DRC_ARGS = ["-c", "print('{\"status\": \"ok\", \"drc\": 0}')"]


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_ev_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


def req(meta: dict) -> AdapterRequest:
    return AdapterRequest(capability="eda", prompt="", meta=meta, timeout=20)


class EdaEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.adapter = EDAAdapter({"name": "fake-easyeda"}, sys.executable, None)

    def test_write_with_verify_success_records_evidence(self):
        res = self.adapter.run(req({"eda_args": WRITE_ARGS, "verify_args": VERIFY_ARGS}))
        self.assertTrue(res.ok, res.error)
        ev = res.evidence
        self.assertEqual(ev["kind"], "eda_write_verify")
        self.assertTrue(ev["verified"])
        self.assertEqual(ev["action_args"], WRITE_ARGS)
        self.assertEqual(ev["verify_args"], VERIFY_ARGS)
        self.assertEqual(ev["write"]["exit_code"], 0)
        self.assertIn("saved ok", ev["write"]["output"])
        self.assertEqual(ev["verify"]["json"], {"ok": True, "nets": 3})
        self.assertIn("回读校验", res.text)
        self.assertIn("nets", res.text)

    def test_write_verify_failure_marks_result_failed(self):
        res = self.adapter.run(req({"eda_args": WRITE_ARGS, "verify_args": VERIFY_FAIL_ARGS}))
        self.assertFalse(res.ok)
        self.assertIn("回读校验失败", res.error)
        ev = res.evidence
        self.assertEqual(ev["kind"], "eda_write_verify")
        self.assertFalse(ev["verified"])
        self.assertEqual(ev["verify"]["exit_code"], 3)
        self.assertIn("mismatch", ev["verify"]["output"])

    def test_write_without_verify_rejected_without_evidence(self):
        res = self.adapter.run(req({"eda_args": WRITE_ARGS}))
        self.assertFalse(res.ok)
        self.assertIn("回读校验", res.error)
        self.assertIsNone(res.evidence)

    def test_read_action_json_evidence(self):
        res = self.adapter.run(req({"eda_args": DRC_ARGS}))
        self.assertTrue(res.ok, res.error)
        ev = res.evidence
        self.assertEqual(ev["kind"], "eda_action")
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["json"], {"status": "ok", "drc": 0})

    def test_write_command_failure_records_evidence(self):
        res = self.adapter.run(req({"eda_args": ["-c", "import sys; print('save boom'); sys.exit(2)"],
                                    "verify_args": VERIFY_ARGS}))
        self.assertFalse(res.ok)
        ev = res.evidence
        self.assertEqual(ev["kind"], "eda_write")
        self.assertEqual(ev["exit_code"], 2)
        self.assertIn("save boom", ev["output"])


class EvidencePersistenceTests(unittest.TestCase):
    def _fake_eda_wb(self) -> Workbench:
        wb = make_wb()
        wb.config.eda_executable = sys.executable
        wb.registry.eda_env = None  # 不走真实环境探测，直接用 python 充当 easyeda
        return wb

    def test_registry_logs_evidence_to_executions(self):
        wb = self._fake_eda_wb()
        tid = wb.submit("证据落库测试", "测试 executions 存证据")["id"]
        reg = Registry(wb.db, wb.config, wb.vault)
        res = reg.run("eda", req({"eda_args": WRITE_ARGS, "verify_args": VERIFY_ARGS}),
                      task_id=tid, subtask_id="sub_x")
        self.assertTrue(res.ok, res.error)
        row = wb.db.query_one("SELECT * FROM executions WHERE task_id = ? ORDER BY id DESC LIMIT 1", (tid,))
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "success")
        ev = json.loads(row["evidence_json"])
        self.assertEqual(ev["kind"], "eda_write_verify")
        self.assertTrue(ev["verified"])
        detail = wb.task_detail(tid)
        latest = detail["executions"][0]
        self.assertIsInstance(latest["evidence"], dict)
        self.assertEqual(latest["evidence"]["verify"]["json"], {"ok": True, "nets": 3})

    def test_execution_failure_evidence_logged(self):
        wb = self._fake_eda_wb()
        tid = wb.submit("证据失败测试", "回读失败也要留证据")["id"]
        reg = Registry(wb.db, wb.config, wb.vault)
        res = reg.run("eda", req({"eda_args": WRITE_ARGS, "verify_args": VERIFY_FAIL_ARGS}),
                      task_id=tid, subtask_id="sub_y")
        self.assertFalse(res.ok)
        row = wb.db.query_one("SELECT * FROM executions WHERE task_id = ? ORDER BY id DESC LIMIT 1", (tid,))
        self.assertEqual(row["status"], "failed")
        ev = json.loads(row["evidence_json"])
        self.assertFalse(ev["verified"])
        self.assertEqual(ev["verify"]["exit_code"], 3)

    def test_executor_stores_evidence_on_subtask_until_acceptance(self):
        wb = self._fake_eda_wb()
        t = wb.submit("证据链任务", "第一个子任务走 EDA 写入并回读，其余走文本。")
        t = wb.approve(t["id"])  # G1 -> G2
        subs = wb.subtasks(t["id"])
        self.assertEqual(len(subs), 3)
        # 把第 1 个子任务改成 EDA 写入 + 回读校验
        wb.db.execute("UPDATE tasks SET capability = 'eda' WHERE id = ?", (subs[0]["id"],))
        task_row = wb.db.query_one("SELECT plan_json FROM tasks WHERE id = ?", (t["id"],))
        plan = json.loads(task_row["plan_json"])
        plan["subtasks"][0]["capability"] = "eda"
        plan["subtasks"][0]["eda_args"] = WRITE_ARGS
        plan["subtasks"][0]["verify_args"] = VERIFY_ARGS
        wb.db.execute("UPDATE tasks SET plan_json = ? WHERE id = ?", (json.dumps(plan, ensure_ascii=False), t["id"]))

        t = wb.approve(t["id"])  # G2 -> G3
        self.assertEqual(t["stage"], S.STAGE_G3)
        t = wb.approve(t["id"])  # G3 -> executing -> G4
        detail = wb.task_detail(t["id"])
        self.assertEqual(detail["stage"], S.STAGE_G4)

        eda_sub = [s for s in detail["subtasks"] if s["capability"] == "eda"][0]
        self.assertEqual(eda_sub["status"], "completed")
        ev = eda_sub["evidence"]
        self.assertIsInstance(ev, dict)
        self.assertTrue(ev["verified"])
        self.assertEqual(ev["kind"], "eda_write_verify")
        # 证据同时进了 executions
        eda_execs = [e for e in detail["executions"] if e["capability"] == "eda"]
        self.assertTrue(eda_execs)
        self.assertTrue(any((e.get("evidence") or {}).get("verified") for e in eda_execs))
        # 文本子任务的 evidence 为 None
        text_sub = [s for s in detail["subtasks"] if s["capability"] == "text"][0]
        self.assertIsNone(text_sub["evidence"])

    def test_executor_records_evidence_on_blocked_subtask(self):
        wb = self._fake_eda_wb()
        t = wb.submit("证据失败任务", "EDA 回读失败要阻断并留证据")
        t = wb.approve(t["id"])
        subs = wb.subtasks(t["id"])
        wb.db.execute("UPDATE tasks SET capability = 'eda' WHERE id = ?", (subs[0]["id"],))
        row = wb.db.query_one("SELECT plan_json FROM tasks WHERE id = ?", (t["id"],))
        plan = json.loads(row["plan_json"])
        plan["subtasks"][0]["capability"] = "eda"
        plan["subtasks"][0]["eda_args"] = WRITE_ARGS
        plan["subtasks"][0]["verify_args"] = VERIFY_FAIL_ARGS
        wb.db.execute("UPDATE tasks SET plan_json = ? WHERE id = ?", (json.dumps(plan, ensure_ascii=False), t["id"]))
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        detail = wb.task_detail(t["id"])
        self.assertEqual(detail["status"], S.STATUS_BLOCKED)
        eda_sub = [s for s in detail["subtasks"] if s["capability"] == "eda"][0]
        self.assertEqual(eda_sub["status"], "blocked")
        self.assertIn("回读校验失败", eda_sub["error"])
        self.assertFalse(eda_sub["evidence"]["verified"])
        self.assertEqual(eda_sub["evidence"]["verify"]["exit_code"], 3)

    def test_migration_005_columns_exist(self):
        wb = make_wb()
        self.assertGreaterEqual(wb.db.schema_version(), 5)
        cols_exec = {r["name"] for r in wb.db.query("PRAGMA table_info(executions)")}
        cols_task = {r["name"] for r in wb.db.query("PRAGMA table_info(tasks)")}
        self.assertIn("evidence_json", cols_exec)
        self.assertIn("evidence_json", cols_task)


class EdaWriteClassificationTests(unittest.TestCase):
    """_is_write 改为「顶层命令 + 子命令」白名单判定。"""

    def test_read_commands_not_misclassified(self):
        from workbench.adapters.eda import _is_write
        self.assertFalse(_is_write(["health"]))
        self.assertFalse(_is_write(["pcb", "board-info"]))
        self.assertFalse(_is_write(["pcb", "drc", "--project", "x"]))
        self.assertFalse(_is_write(["pcb", "dump"]))
        self.assertFalse(_is_write(["doc", "ls", "--project", "x"]))
        self.assertFalse(_is_write(["doc", "ready"]))
        self.assertFalse(_is_write(["project", "info"]))
        self.assertFalse(_is_write(["board", "list"]))
        self.assertFalse(_is_write(["sch", "connectivity"]))
        self.assertFalse(_is_write(["lib", "search", "STM32"]))
        self.assertFalse(_is_write(["debug", "connector-logs"]))
        self.assertFalse(_is_write(["selection", "get"]))

    def test_write_commands_classified(self):
        from workbench.adapters.eda import _is_write
        self.assertTrue(_is_write(["pcb", "place", "--payload", "{}"]))
        self.assertTrue(_is_write(["pcb", "align", "left"]))
        self.assertTrue(_is_write(["pcb", "clear"]))
        self.assertTrue(_is_write(["sch", "connect", "--payload", "{}"]))
        self.assertTrue(_is_write(["board", "create"]))
        self.assertTrue(_is_write(["debug", "exec", "--code", "return 1"]))
        self.assertTrue(_is_write(["call", "pcb.place"]))
        self.assertTrue(_is_write(["apply", "plan.json"]))
        self.assertTrue(_is_write(["doc", "reload"]))
        self.assertTrue(_is_write(["lib", "device", "create"]))

    def test_unknown_subcommand_defaults_to_write(self):
        from workbench.adapters.eda import _is_write
        self.assertTrue(_is_write(["pcb", "some-new-command"]))
        self.assertTrue(_is_write(["sch", "offset"]))

    def test_leading_flags_still_detected(self):
        from workbench.adapters.eda import _is_write
        self.assertTrue(_is_write(["--project", "demo", "pcb", "place"]))
        self.assertFalse(_is_write(["--project", "demo", "doc", "ls"]))

    def test_script_fallback_keeps_old_heuristic(self):
        from workbench.adapters.eda import _is_write
        self.assertTrue(_is_write(["-c", "print('saved ok')"]))
        self.assertFalse(_is_write(["-c", "print('{\"status\": \"ok\"}')"]))

    def test_write_without_verify_args_rejected(self):
        adapter = EDAAdapter({"name": "fake-easyeda"}, sys.executable, None)
        res = adapter.run(req({"eda_args": ["pcb", "place", "--payload", "{}"]}))
        self.assertFalse(res.ok)
        self.assertIn("回读校验", res.error)


if __name__ == "__main__":
    unittest.main()

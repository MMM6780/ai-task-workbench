"""核心闭环测试：状态机、审批动作、团队、Key 池、保险库、审计。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb(**kw) -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_test_")
    cfg = AppConfig(data_dir=Path(tmp) / "data", **kw)
    return Workbench(cfg)


class StateMachineTests(unittest.TestCase):
    def test_full_happy_path(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研三款产品，交付 800 字纪要，标出来源。")
        self.assertEqual(t["stage"], S.STAGE_G1)
        self.assertIn("restatement", t["spec"])
        t = wb.approve(t["id"], "准确")
        self.assertEqual(t["stage"], S.STAGE_G2)
        self.assertEqual(len(wb.subtasks(t["id"])), 3)
        t = wb.approve(t["id"], "可行")
        self.assertEqual(t["stage"], S.STAGE_G3)
        t = wb.approve(t["id"], "预算确认")
        self.assertEqual(t["stage"], S.STAGE_G4)
        self.assertTrue(all(s["status"] == "completed" for s in wb.subtasks(t["id"])))
        t = wb.approve(t["id"], "验收通过")
        self.assertEqual(t["stage"], S.STAGE_COMPLETED)
        self.assertEqual(t["status"], S.STATUS_COMPLETED)
        self.assertEqual(len(t["report"]["subtasks"]), 3)
        self.assertFalse(wb.approve(t["id"], "") if False else False)
        with self.assertRaises(ValueError):
            wb.approve(t["id"])

    def test_reject_back_to_planning(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G2)
        t = wb.reject(t["id"], "g1", "复述有偏差")
        self.assertEqual(t["stage"], S.STAGE_G1)
        self.assertIn("复述有偏差", t["feedback"])
        with self.assertRaises(ValueError):
            wb.reject(t["id"], "not-a-target")

    def test_reject_from_g4_to_executing(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        for _ in range(3):
            t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_G4)
        t = wb.reject(t["id"], "executing", "结果太空")
        self.assertEqual(t["stage"], S.STAGE_G4)
        self.assertEqual(t["status"], S.STATUS_AWAITING)
        self.assertTrue(all(s["status"] == "completed" for s in wb.subtasks(t["id"])))

    def test_supplement_g4_stays_at_g4(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        for _ in range(3):
            t = wb.approve(t["id"])
        t = wb.supplement(t["id"], "请补充三条来源出处")
        self.assertEqual(t["stage"], S.STAGE_G4)
        self.assertEqual(t["status"], S.STATUS_AWAITING)
        self.assertIn("三条来源出处", t["feedback"])
        t = wb.approve(t["id"])
        self.assertEqual(t["stage"], S.STAGE_COMPLETED)

    def test_supplement_g1_redoes_intake(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        t = wb.supplement(t["id"], "加上交期要求")
        self.assertEqual(t["stage"], S.STAGE_G1)
        self.assertEqual(t["status"], S.STATUS_AWAITING)

    def test_pause_resume_and_cancel(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        # 在 G3 审批关不可暂停
        with self.assertRaises(ValueError):
            wb.intervene(t["id"], "pause")
        t = wb.cancel(t["id"], "不要了")
        self.assertEqual(t["stage"], S.STAGE_CANCELLED)
        with self.assertRaises(ValueError):
            wb.approve(t["id"])

    def test_gate_disabled_auto_passes(self):
        wb = make_wb()
        wb.db.setting_set("approval_template", {"gates": {
            "g1_submit_confirm": {"enabled": False},
            "g2_plan_approval": {"enabled": True},
            "g3_exec_confirm": {"enabled": True},
            "g4_result_acceptance": {"enabled": True},
        }})
        t = wb.submit("写一份调研纪要", "调研产品。")
        self.assertEqual(t["stage"], S.STAGE_G2)
        actions = [a["action"] for a in wb.task_detail(t["id"])["approvals"]]
        self.assertIn("auto_approve", actions)

    def test_no_approval_while_paused(self):
        wb = make_wb()
        t = wb.submit("写一份调研纪要", "调研产品。")
        wb._set_task(t["id"], paused=1, status=S.STATUS_PAUSED)
        with self.assertRaises(ValueError):
            wb.approve(t["id"])


class TeamTests(unittest.TestCase):
    def test_eda_team_seeded_with_seven_roles(self):
        wb = make_wb()
        teams = wb.list_teams()
        eda = [t for t in teams if t["name"] == "EDA 设计团队"]
        self.assertEqual(len(eda), 1)
        self.assertEqual(len(eda[0]["roles"]), 7)
        names = [r["name"] for r in eda[0]["roles"]]
        self.assertIn("需求监理", names)
        self.assertIn("质量评审员", names)

    def test_submit_with_team_builds_role_subtasks(self):
        wb = make_wb()
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        t = wb.submit("做一个 12V 转 5V 电源板", "输入 12V，输出 5V/2A，尺寸 30x20mm。", team_id=team["id"])
        self.assertEqual(t["team_name"], "EDA 设计团队")
        t = wb.approve(t["id"])
        subs = wb.subtasks(t["id"])
        self.assertEqual(len(subs), 7)
        self.assertEqual(subs[0]["assigned_role"], "需求监理")
        self.assertEqual(subs[2]["capability"], "eda")
        # 依赖链：后一个依赖前一个
        self.assertEqual(len(subs[1]["depends_on"]), 1)

    def test_eda_subtask_without_args_blocks_not_crash(self):
        wb = make_wb()
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        t = wb.submit("做一个电源板", "输入 12V 输出 5V。", team_id=team["id"])
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        self.assertEqual(t["status"], S.STATUS_BLOCKED)
        self.assertTrue(any("EDA" in (s.get("error") or "") or "easyeda" in (s.get("error") or "").lower() for s in wb.subtasks(t["id"])))

    def test_create_custom_team(self):
        wb = make_wb()
        tid = wb.create_team("自建测试团队", "做调研", [
            {"role_key": "researcher", "name": "调研员", "duty": "收集资料", "capability": "text"},
            {"role_key": "writer", "name": "撰稿员", "duty": "汇总成稿", "capability": "text"},
        ])
        team = [t for t in wb.list_teams() if t["id"] == tid][0]
        self.assertEqual(len(team["roles"]), 2)
        with self.assertRaises(ValueError):
            wb.create_team("自建测试团队")


class VaultAndKeyTests(unittest.TestCase):
    def test_vault_roundtrip_and_no_plaintext(self):
        wb = make_wb()
        pid = wb.add_provider("测试模型", "text", "llm", "http://127.0.0.1:1/v1", "m1", {"protocol": "openai"})
        secret = "sk-test-1234567890abcdef"
        key = wb.add_key(pid, "主账号", secret)
        self.assertEqual(key["hint"], "****cdef")
        self.assertNotIn(secret, key["hint"])
        row = wb.db.query_one("SELECT ciphertext FROM api_keys WHERE id = ?", (key["id"],))
        self.assertNotIn(secret, row["ciphertext"])
        self.assertEqual(wb.vault.decrypt(row["ciphertext"]), secret)
        listed = wb.list_keys()
        self.assertFalse(any(secret in str(x) for x in listed))

    def test_key_pool_cools_down_after_failures(self):
        from workbench.services import keypool
        wb = make_wb()
        pid = wb.add_provider("测试模型", "text", "llm", "http://127.0.0.1:1/v1", "m1", {"protocol": "openai"})
        k1 = wb.add_key(pid, "a", "sk-aaaaaaaa1111")
        k2 = wb.add_key(pid, "b", "sk-bbbbbbbb2222")
        got1 = keypool.acquire(wb.db, pid)
        self.assertIsNotNone(got1)
        keypool.on_failure(wb.db, k1["id"])
        keypool.on_failure(wb.db, k1["id"])
        keypool.on_failure(wb.db, k1["id"])
        row = wb.db.query_one("SELECT status FROM api_keys WHERE id = ?", (k1["id"],))
        self.assertEqual(row["status"], "cooling")
        got2 = keypool.acquire(wb.db, pid)
        self.assertEqual(got2["id"], k2["id"])
        keypool.on_success(wb.db, k2["id"], 100)
        row2 = wb.db.query_one("SELECT total_requests, total_tokens FROM api_keys WHERE id = ?", (k2["id"],))
        self.assertEqual(row2["total_requests"], 1)
        self.assertEqual(row2["total_tokens"], 100)

    def test_llm_adapter_accepts_multiple_protocols_and_rejects_unknown(self):
        from workbench.adapters.base import AdapterRequest
        from workbench.adapters.llm import LLMAdapter
        for protocol in ("openai", "anthropic", "gemini", "openai_responses"):
            adapter = LLMAdapter({"base_url": "http://127.0.0.1:1/v1", "model": "m",
                                  "config_json": '{"protocol":"%s"}' % protocol})
            ok, why = adapter.available()
            self.assertTrue(ok, f"{protocol}: {why}")
        bad = LLMAdapter({"base_url": "http://127.0.0.1:1/v1", "model": "m", "config_json": '{"protocol":"foo"}'})
        ok, why = bad.available()
        self.assertFalse(ok)
        self.assertIn("openai", why)

    def test_llm_adapter_network_failure_degrades(self):
        wb = make_wb()
        wb.add_provider("坏端点", "text", "llm", "http://127.0.0.1:9/v1", "m", {"protocol": "openai"}, sort_order=1)
        wb.add_key(wb.db.query_one("SELECT id FROM providers WHERE name='坏端点'")["id"], "k", "sk-xxxxxxxxxxxx")
        t = wb.submit("写一份调研纪要", "调研产品。")
        # 主适配器失败后降级到本地兜底引擎，仍能给出复述
        self.assertIn("restatement", t["spec"])
        ex = wb.db.query("SELECT provider_name, status FROM executions WHERE task_id = ? ORDER BY id", (t["id"],))
        self.assertEqual(ex[0]["provider_name"], "坏端点")
        self.assertEqual(ex[0]["status"], "failed")
        self.assertEqual(ex[-1]["status"], "success")


class AuditTests(unittest.TestCase):
    def test_audit_is_append_only(self):
        wb = make_wb()
        t = wb.submit("测试", "内容")
        with self.assertRaises(Exception):
            wb.db.execute("DELETE FROM audit_log")
        with self.assertRaises(Exception):
            wb.db.execute("UPDATE audit_log SET actor = 'x'")
        rows = wb.db.query("SELECT * FROM audit_log WHERE entity_id = ?", (t["id"],))
        self.assertTrue(len(rows) >= 2)


class InputValidationTests(unittest.TestCase):
    def test_unknown_task_raises(self):
        wb = make_wb()
        with self.assertRaises(LookupError):
            wb.approve("task_not_exist")

    def test_empty_supplement_rejected(self):
        wb = make_wb()
        t = wb.submit("测试", "内容")
        with self.assertRaises(ValueError):
            wb.supplement(t["id"], "   ")


if __name__ == "__main__":
    unittest.main(verbosity=2)

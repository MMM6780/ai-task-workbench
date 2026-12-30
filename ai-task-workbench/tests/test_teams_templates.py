"""Phase 2：内置团队、团队可视化编辑、任务模板库与任务级审批模板。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_tpl_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class BuiltinTeamTests(unittest.TestCase):
    def test_four_builtin_teams_seeded_with_roles(self):
        wb = make_wb()
        teams = {t["name"]: t for t in wb.list_teams()}
        for name, n_roles in (("EDA 设计团队", 7), ("调研团队", 3), ("内容团队", 3), ("数据分析团队", 3)):
            self.assertIn(name, teams)
            self.assertTrue(teams[name]["is_builtin"])
            self.assertEqual(len(teams[name]["roles"]), n_roles, name)
        # 幂等：再次初始化不重复插入
        from workbench.services import seed
        seed.ensure_seed(wb.db)
        self.assertEqual(len(wb.list_teams()), 4)
        # 调研团队能力含 search（检索员）
        research = teams["调研团队"]
        self.assertIn("search", [r["capability"] for r in research["roles"]])


class TeamEditTests(unittest.TestCase):
    def test_rename_and_update_description(self):
        wb = make_wb()
        eda = [t for t in wb.list_teams() if t["is_builtin"]][0]
        with self.assertRaises(ValueError):
            wb.update_team(eda["id"], {"name": "内容团队"})  # 重名
        with self.assertRaises(ValueError):
            wb.update_team(eda["id"], {"name": "  "})
        t = wb.update_team(eda["id"], {"name": "EDA 设计团队（改）", "description": "新说明"})
        self.assertEqual(t["name"], "EDA 设计团队（改）")
        self.assertEqual(t["description"], "新说明")
        self.assertTrue(t["is_builtin"])

    def test_builtin_cannot_be_deleted_but_custom_can(self):
        wb = make_wb()
        eda = [t for t in wb.list_teams() if t["is_builtin"]][0]
        with self.assertRaises(ValueError):
            wb.delete_team(eda["id"])
        tid = wb.create_team("临时团队", "", [{"role_key": "a", "name": "甲", "duty": "x", "capability": "text"}])
        task = wb.submit("关联团队的任务", "说明", team_id=tid)
        self.assertEqual(task["team_id"], tid)
        wb.delete_team(tid)
        self.assertIsNone(wb.get_team(tid))
        self.assertIsNone(wb.get_task(task["id"])["team_id"])  # 任务保留，团队引用清空

    def test_copy_team_then_edit_roles(self):
        wb = make_wb()
        eda = [t for t in wb.list_teams() if t["is_builtin"]][0]
        copy_id = wb.copy_team(eda["id"])
        copied = wb.get_team(copy_id)
        self.assertEqual(copied["name"], "EDA 设计团队（副本）")
        self.assertFalse(copied["is_builtin"])
        self.assertEqual(len(copied["roles"]), len(eda["roles"]))
        # 再复制一次自动避让重名
        copy2 = wb.copy_team(eda["id"])
        self.assertEqual(wb.get_team(copy2)["name"], "EDA 设计团队（副本）2")
        # 修改角色
        role = copied["roles"][0]
        updated = wb.update_team_role(copy_id, role["id"], {
            "duty": "新职责", "prompt": "新提示词", "capability": "search",
            "tools": ["web_search"], "input_artifacts": ["原始需求"], "output_artifacts": ["新产物"],
        })
        self.assertEqual(updated["duty"], "新职责")
        self.assertEqual(updated["prompt"], "新提示词")
        self.assertEqual(updated["capability"], "search")
        self.assertEqual(wb.get_team(copy_id)["roles"][0]["tools"], ["web_search"])
        self.assertEqual(wb.get_team(copy_id)["roles"][0]["output_artifacts"], ["新产物"])
        # 删除角色
        wb.delete_team_role(copy_id, role["id"])
        self.assertEqual(len(wb.get_team(copy_id)["roles"]), len(copied["roles"]) - 1)
        with self.assertRaises(ValueError):
            wb.update_team_role(copy_id, 999999, {"duty": "x"})
        with self.assertRaises(ValueError):
            wb.delete_team_role(copy_id, 999999)
        # 删除副本不影响内置原版
        wb.delete_team(copy_id)
        self.assertEqual(len(wb.get_team(eda["id"])["roles"]), 7)

    def test_role_key_conflict_rejected(self):
        wb = make_wb()
        tid = wb.create_team("键冲突团队", "", [
            {"role_key": "a", "name": "甲", "duty": "", "capability": "text"},
            {"role_key": "b", "name": "乙", "duty": "", "capability": "text"},
        ])
        team = wb.get_team(tid)
        with self.assertRaises(ValueError):
            wb.update_team_role(tid, team["roles"][1]["id"], {"role_key": "a"})


class TaskTemplateTests(unittest.TestCase):
    def test_template_crud_and_validation(self):
        wb = make_wb()
        self.assertEqual(wb.list_task_templates(), [])
        with self.assertRaises(ValueError):
            wb.save_task_template({"name": " "})
        with self.assertRaises(ValueError):
            wb.save_task_template({"name": "坏团队", "team_id": 999999})
        tpl = wb.save_task_template({"name": "调研周报", "description": "写一份周报", "team_id": 2})
        self.assertTrue(tpl["id"].startswith("tpl_"))
        self.assertEqual(len(wb.list_task_templates()), 1)
        upd = wb.save_task_template({"id": tpl["id"], "name": "调研周报 v2", "description": "新需求", "team_id": None})
        self.assertEqual(upd["name"], "调研周报 v2")
        self.assertIsNone(upd["team_id"])
        self.assertEqual(len(wb.list_task_templates()), 1)
        with self.assertRaises(ValueError):
            wb.save_task_template({"id": "tpl_nope", "name": "x"})
        wb.delete_task_template(tpl["id"])
        self.assertEqual(wb.list_task_templates(), [])
        with self.assertRaises(ValueError):
            wb.delete_task_template(tpl["id"])

    def test_delete_team_clears_template_reference(self):
        wb = make_wb()
        tid = wb.create_team("模板用团队", "", [])
        tpl = wb.save_task_template({"name": "带团队", "description": "d", "team_id": tid})
        wb.delete_team(tid)
        after = [t for t in wb.list_task_templates() if t["id"] == tpl["id"]][0]
        self.assertIsNone(after["team_id"])

    def test_task_level_approval_template_overrides_global(self):
        wb = make_wb()
        # 全局 G1 开启；任务模板关闭 G1、开启 G2
        tpl = wb.save_task_template({
            "name": "免确认模板", "description": "需求", "team_id": None,
            "approval_template": {"gates": {
                "g1_submit_confirm": {"enabled": False},
                "g2_plan_approval": {"enabled": True},
            }},
        })
        task = wb.submit("用模板提交", "写一份说明", approval_template=tpl["approval_template"])
        self.assertEqual(task["stage"], S.STAGE_G2)  # G1 自动通过
        self.assertIsNotNone(task["approval_template"])
        # 全局开关未被改写
        self.assertTrue(wb.gate_enabled("g1_submit_confirm"))
        # 普通任务仍走全局 G1
        plain = wb.submit("普通提交", "写一份说明")
        self.assertEqual(plain["stage"], S.STAGE_G1)


if __name__ == "__main__":
    unittest.main()

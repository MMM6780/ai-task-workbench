"""Phase 3.5：EDA 团队模板版本化（模板基线版本跟随 easyeda-agent、自定义标记、升级 skill 不覆盖模板）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api import build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.services import seed  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_eda_tpl_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


def eda_team(wb: Workbench) -> dict:
    return [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]


class EdaTemplateTests(unittest.TestCase):
    def test_new_db_records_eda_template_version(self):
        wb = make_wb()
        from workbench.db.database import latest_schema_version
        self.assertEqual(wb.db.schema_version(), latest_schema_version())
        team = eda_team(wb)
        tpl = team["template"]
        self.assertEqual(tpl["source"], seed.EDA_TEMPLATE_SOURCE)
        self.assertEqual(tpl["version"], seed.EDA_TEMPLATE_VERSION)
        self.assertFalse(tpl["modified"])
        self.assertEqual(tpl["hash"], tpl["baseline_hash"])
        # 角色工具绑定已写入（EDA 角色带 easyeda 命令名）
        by_key = {r["role_key"]: r for r in team["roles"]}
        self.assertIn("easyeda lib", by_key["selector"]["tools"])
        self.assertIn("easyeda sch", by_key["schematic"]["tools"])
        self.assertIn("easyeda pcb", by_key["pcb"]["tools"])
        self.assertIn("easyeda audit", by_key["qa_reviewer"]["tools"])
        self.assertIn("easyeda bom", by_key["delivery"]["tools"])
        status = wb.eda_template_status()
        self.assertTrue(status["available"])
        self.assertEqual(status["template_version"], seed.EDA_TEMPLATE_VERSION)
        self.assertFalse(status["modified"])
        self.assertFalse(status["upgradable"])
        self.assertIsNone(status["version_match"])  # 未探测 CLI 时不做判断

    def test_modifying_role_marks_modified_and_survives_restart(self):
        wb = make_wb()
        team = eda_team(wb)
        role = [r for r in team["roles"] if r["role_key"] == "schematic"][0]
        wb.update_team_role(team["id"], role["id"], {"prompt": "自定义原理图提示词 v2", "tools": ["easyeda sch"]})
        self.assertTrue(wb.eda_template_status()["modified"])
        # 重启（重新打开同一数据目录）后角色内容仍在、模板版本不变、仍标记为已修改
        wb2 = Workbench(AppConfig(data_dir=wb.config.data_dir))
        team2 = eda_team(wb2)
        role2 = [r for r in team2["roles"] if r["role_key"] == "schematic"][0]
        self.assertEqual(role2["prompt"], "自定义原理图提示词 v2")
        self.assertEqual(role2["tools"], ["easyeda sch"])
        self.assertEqual(team2["template"]["version"], seed.EDA_TEMPLATE_VERSION)
        self.assertTrue(team2["template"]["modified"])

    def test_skill_upgrade_does_not_overwrite_template(self):
        wb = make_wb()
        before = eda_team(wb)
        with mock.patch.object(seed, "EDA_TEMPLATE_VERSION", "v1.29.0"):
            seed.ensure_seed(wb.db)  # 模拟升级 skill 后重新执行种子逻辑
            after = eda_team(wb)
            self.assertEqual([r["prompt"] for r in after["roles"]], [r["prompt"] for r in before["roles"]])
            self.assertEqual([r["tools"] for r in after["roles"]], [r["tools"] for r in before["roles"]])
            self.assertEqual(after["template"]["version"], "v1.28.0")  # 模板仍记录其基线版本
            self.assertEqual(after["template"]["hash"], before["template"]["hash"])
            status = wb.eda_template_status()
            self.assertTrue(status["upgradable"])
            self.assertEqual(status["latest_version"], "v1.29.0")
            self.assertEqual(status["template_version"], "v1.28.0")

    def test_backfill_existing_team_without_template_fields(self):
        wb = make_wb()
        wb.db.execute(
            "UPDATE teams SET template_source = '', template_version = '', template_hash = '', template_meta_json = NULL "
            "WHERE name = 'EDA 设计团队'"
        )
        seed.ensure_seed(wb.db)
        team = eda_team(wb)
        self.assertEqual(team["template"]["version"], seed.EDA_TEMPLATE_VERSION)
        self.assertFalse(team["template"]["modified"])
        self.assertTrue(team["template"]["meta"].get("backfilled"))

    def test_backfill_detects_preexisting_customization(self):
        wb = make_wb()
        team = eda_team(wb)
        role = [r for r in team["roles"] if r["role_key"] == "pcb"][0]
        wb.update_team_role(team["id"], role["id"], {"prompt": "改造过的 PCB 提示词"})
        wb.db.execute(
            "UPDATE teams SET template_source = '', template_version = '', template_hash = '', template_meta_json = NULL "
            "WHERE id = ?",
            (team["id"],),
        )
        seed.ensure_seed(wb.db)
        team = eda_team(wb)
        self.assertTrue(team["template"]["modified"])
        role = [r for r in team["roles"] if r["role_key"] == "pcb"][0]
        self.assertEqual(role["prompt"], "改造过的 PCB 提示词")

    def test_status_compares_current_cli_version(self):
        wb = make_wb()
        wb.eda_env._result = {"cli": {"version": "v1.28.0"}, "ready": True}
        status = wb.eda_template_status()
        self.assertEqual(status["cli_version"], "v1.28.0")
        self.assertTrue(status["version_match"])
        wb.eda_env._result = {"cli": {"version": "v1.27.0"}, "ready": False}
        status = wb.eda_template_status()
        self.assertFalse(status["version_match"])

    def test_api_teams_includes_template_status(self):
        wb = make_wb()
        router = build_router(wb)
        status, data = router.dispatch("GET", "/api/teams")
        self.assertEqual(status, 200)
        self.assertIn("eda_template", data)
        self.assertEqual(data["eda_template"]["template_version"], seed.EDA_TEMPLATE_VERSION)
        team = [t for t in data["teams"] if t["name"] == "EDA 设计团队"][0]
        self.assertEqual(team["template"]["source"], "easyeda-agent")
        self.assertFalse(team["template"]["modified"])
        # 其他内置团队不带模板基线
        other = [t for t in data["teams"] if t["name"] == "调研团队"][0]
        self.assertEqual(other["template"]["version"], "")


if __name__ == "__main__":
    unittest.main()

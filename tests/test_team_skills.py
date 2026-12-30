"""团队模板文件夹（teams/<folder>/）与技能/插件目录（Phase D）测试。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api.http import ApiError  # noqa: E402
from workbench.api.router import build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.services import team_files  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


class TeamFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_team_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.wb = Workbench(AppConfig(data_dir=self.tmp / "data", sync_execution=True))
        self.router = build_router(self.wb)

    def test_builtin_teams_exported_on_startup(self):
        teams_dir = Path(self.wb.config.teams_dir)
        folders = [d for d in teams_dir.iterdir() if d.is_dir() and (d / "team.json").exists()]
        self.assertEqual(len(folders), len(self.wb.list_teams()))
        for d in folders:
            meta = json.loads((d / "team.json").read_text(encoding="utf-8"))
            self.assertIn("name", meta)
            self.assertTrue(meta["roles"])
            for entry in meta["roles"]:
                md = d / entry["file"]
                self.assertTrue(md.exists(), entry["file"])
                text = md.read_text(encoding="utf-8")
                self.assertTrue(text.startswith("---\n"))
                self.assertIn("role_key:", text)

    def test_role_md_roundtrip_and_import_creates_custom_team(self):
        team = self.wb.list_teams()[0]
        folder = team_files.team_folder_name(self.wb.get_team(team["id"]))
        meta = json.loads((Path(self.wb.config.teams_dir) / folder / "team.json").read_text(encoding="utf-8"))
        md_path = Path(self.wb.config.teams_dir) / folder / meta["roles"][0]["file"]
        text = md_path.read_text(encoding="utf-8")
        original = team_files.parse_role_md(text)
        modified = original["prompt"] + "\n\n【文件夹改动】额外要求：交付前自检。"
        md_path.write_text(text.replace(original["prompt"], modified), encoding="utf-8")

        before = len(self.wb.list_teams())
        status, data = self.router.dispatch("POST", "/api/teams/import", body={"folder": folder})
        self.assertEqual(status, 200)
        self.assertEqual(len(self.wb.list_teams()), before + 1)
        new_team = data["team"]
        self.assertEqual(new_team["is_builtin"], 0)
        self.assertTrue(new_team["name"].endswith("（导入2）") or new_team["name"].endswith("（导入1）"))
        self.assertIn("【文件夹改动】", new_team["roles"][0]["prompt"])
        # 新团队也被投影为文件夹
        new_folder = Path(self.wb.config.teams_dir) / team_files.team_folder_name(new_team)
        self.assertTrue((new_folder / "team.json").exists())

        # 再导入一次：自动改名，不覆盖已有
        status, data2 = self.router.dispatch("POST", "/api/teams/import", body={"folder": folder, "name": "我的 EDA 团队"})
        self.assertEqual(status, 200)
        self.assertEqual(data2["team"]["name"], "我的 EDA 团队")

        # 删除自定义团队 → 文件夹投影被清理
        self.router.dispatch("DELETE", f"/api/teams/{new_team['id']}")
        self.assertFalse(new_folder.exists())

    def test_export_and_team_folders_api(self):
        team = self.wb.list_teams()[0]
        status, data = self.router.dispatch("POST", f"/api/teams/{team['id']}/export")
        self.assertEqual(status, 200)
        self.assertTrue(Path(data["path"]).is_dir())
        status, data = self.router.dispatch("GET", "/api/team-folders")
        self.assertEqual(status, 200)
        self.assertTrue(data["folders"])
        self.assertIn("folder", data["folders"][0])
        with self.assertRaises(ValueError):
            self.router.dispatch("POST", "/api/teams/import", body={"folder": "../evil"})

    def test_rename_team_moves_folder(self):
        tid = self.wb.create_team("temp-team", "desc", [{"role_key": "a", "name": "角色A", "prompt": "做点事"}])
        old_folder = Path(self.wb.config.teams_dir) / team_files.team_folder_name(self.wb.get_team(tid))
        self.assertTrue((old_folder / "team.json").exists())
        self.wb.update_team(tid, {"name": "renamed-team"})
        new_folder = Path(self.wb.config.teams_dir) / team_files.team_folder_name(self.wb.get_team(tid))
        self.assertNotEqual(old_folder, new_folder)
        self.assertFalse(old_folder.exists())
        self.assertTrue((new_folder / "team.json").exists())


class SkillsPluginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_skills_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.wb = Workbench(AppConfig(data_dir=self.tmp / "data", sync_execution=True))
        self.router = build_router(self.wb)

    def test_skill_crud(self):
        status, data = self.router.dispatch("GET", "/api/skills")
        self.assertEqual(status, 200)
        self.assertEqual(data["skills"], [])

        status, data = self.router.dispatch("POST", "/api/skills", body={"name": "pcb-review", "description": "审查 PCB 设计"})
        self.assertEqual(status, 200)
        d = Path(self.wb.config.skills_dir) / "pcb-review"
        self.assertTrue((d / "SKILL.md").exists())
        self.assertTrue((d / "scripts").is_dir() and (d / "references").is_dir() and (d / "assets").is_dir())
        text = (d / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: pcb-review", text)
        self.assertIn("审查 PCB 设计", text)

        _, data = self.router.dispatch("GET", "/api/skills")
        self.assertEqual(len(data["skills"]), 1)
        self.assertTrue(data["skills"][0]["valid"])
        _, data = self.router.dispatch("GET", "/api/skills/pcb-review")
        self.assertIn("审查 PCB 设计", data["skill"]["body"])

        with self.assertRaises(ValueError):
            self.router.dispatch("POST", "/api/skills", body={"name": "pcb-review"})
        with self.assertRaises(ValueError):
            self.router.dispatch("POST", "/api/skills", body={"name": "Bad Name!"})
        with self.assertRaises(ApiError) as ctx:
            self.router.dispatch("GET", "/api/skills/../etc")
        self.assertIn(ctx.exception.status, (400, 404))

        status, _ = self.router.dispatch("DELETE", "/api/skills/pcb-review")
        self.assertEqual(status, 200)
        self.assertFalse(d.exists())

    def test_plugins_installed_list(self):
        _, data = self.router.dispatch("GET", "/api/plugins")
        self.assertEqual(data["plugins"], [])
        installed = Path(self.wb.config.plugins_dir) / "installed.json"
        installed.write_text(json.dumps({"plugins": [{"name": "demo", "version": "1.0.0", "enabled": True}]}, ensure_ascii=False), encoding="utf-8")
        _, data = self.router.dispatch("GET", "/api/plugins")
        self.assertEqual(data["plugins"][0]["name"], "demo")

    def test_ui_has_skills_page(self):
        root = Path(__file__).resolve().parents[1] / "workbench" / "ui"
        html = (root / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-view="skills"', html)
        js = (root / "js" / "app.js").read_text(encoding="utf-8")
        for token in ("renderSkills", "importTeamFolder", "exportTeamFolder", "newSkill", "doNewSkill"):
            self.assertIn(token, js)


if __name__ == "__main__":
    unittest.main()

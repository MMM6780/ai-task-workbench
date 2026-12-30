"""规划修复：spec 传入规划、EDA 动作/回读校验参数落库与可编辑、EDA 目标工程守卫。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.base import AdapterRequest  # noqa: E402
from workbench.adapters.eda import EDAAdapter  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.orchestration import executor, planner  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_plan_args_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class RecordingRegistry:
    def __init__(self, text: str):
        self.text = text
        self.prompts: list[str] = []
        self.systems: list[str] = []
        self.metas: list[dict] = []
        self.max_tokens: list[int] = []

    def run(self, capability, req, **kw):
        self.prompts.append(req.prompt)
        self.systems.append(req.system or "")
        self.metas.append(dict(req.meta))
        self.max_tokens.append(req.max_tokens)
        return SimpleNamespace(ok=True, text=self.text, error="")


class PlannerPromptTests(unittest.TestCase):
    def test_prompt_has_eda_guidance_role_tools_and_normalized_args(self):
        wb = make_wb()
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        task = {"id": "task_x", "title": "和风清音", "description": "x", "team_id": team["id"]}
        spec = {"goal": "完成 KAZE_CLEAN 工程"}
        reg = RecordingRegistry(json.dumps({"summary": "s", "subtasks": [
            {"title": "选型", "capability": "eda", "role": "选型工程师",
             "eda_args": ["lib", "search", "LM358"], "verify_args": "sch check --json"},
            {"title": "写入", "capability": "eda", "role": "原理图工程师",
             "eda_args": "sch check --json", "verify_args": ["sch", "check", "--json"]},
        ]}))
        plan, _res = planner.run_plan(reg, wb.db, task, spec, "")
        prompt = reg.prompts[0]
        system = reg.systems[0]
        self.assertIn("完成 KAZE_CLEAN 工程", prompt)
        self.assertIn("eda_args", system)
        self.assertIn("verify_args", system)
        self.assertIn("easyeda lib", prompt)
        self.assertGreaterEqual(reg.max_tokens[0], 4000)
        self.assertEqual(plan["subtasks"][0]["eda_args"], ["lib", "search", "LM358"])
        self.assertEqual(plan["subtasks"][0]["verify_args"], ["sch", "check", "--json"])
        self.assertEqual(plan["subtasks"][1]["eda_args"], ["sch", "check", "--json"])
        self.assertEqual(plan["subtasks"][1]["verify_args"], ["sch", "check", "--json"])


class EnginePlanningTests(unittest.TestCase):
    def test_planning_reads_spec_json_and_persists_eda_args(self):
        wb = make_wb()
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        desc = "C:\\Users\\x\\Documents\\LCEDA-Pro\\projects\\KAZE_CLEAN_和风清音，完成。"
        t = wb.submit("和风清音", desc, team_id=team["id"])
        reg = RecordingRegistry(json.dumps({"summary": "s", "subtasks": [
            {"title": "读工程信息", "capability": "eda", "role": "选型工程师",
             "eda_args": ["project", "info"], "verify_args": []},
        ]}))
        wb.registry = reg
        t = wb.approve(t["id"])  # G1 -> planning
        self.assertEqual(t["stage"], "g2_plan_approval")
        spec = wb.get_task(t["id"])["spec"] or {}
        self.assertTrue(spec.get("goal"))
        self.assertIn("KAZE_CLEAN", reg.prompts[0])
        self.assertEqual(reg.metas[0]["spec"].get("goal"), spec.get("goal"))
        detail = wb.task_detail(t["id"])
        st = detail["subtasks"][0]
        self.assertEqual(st["eda_args"], ["project", "info"])
        self.assertEqual(detail["plan"]["subtasks"][0]["eda_args"], ["project", "info"])

        sid = st["id"]
        detail = wb.update_subtask(t["id"], sid, {
            "eda_args": ["sch", "check", "--json"],
            "verify_args": ["sch", "check", "--json"],
        })
        st = [s for s in detail["subtasks"] if s["id"] == sid][0]
        self.assertEqual(st["eda_args"], ["sch", "check", "--json"])
        self.assertEqual(st["verify_args"], ["sch", "check", "--json"])
        self.assertEqual(detail["plan"]["subtasks"][0]["verify_args"], ["sch", "check", "--json"])


class ExecutorMetaTests(unittest.TestCase):
    def test_build_prompt_meta_reads_target_project_and_args(self):
        task = {"id": "task_z", "description": "C:\\Users\\x\\Documents\\LCEDA-Pro\\projects\\KAZE_CLEAN_和风清音，完成。"}
        st = {"title": "读工程", "capability": "eda", "sort_order": 0,
              "eda_args_json": json.dumps(["project", "info"]), "verify_args_json": "[]"}
        meta, _prompt = executor._build_prompt_meta(task, st, [], None)
        self.assertEqual(meta["eda_project"], "KAZE_CLEAN_和风清音")
        self.assertEqual(meta["eda_args"], ["project", "info"])
        self.assertNotIn("verify_args", meta)

    def test_target_project_from_eprj3_path(self):
        self.assertEqual(
            executor._target_project({"description": "打开 C:\\x\\KAZE_CLEAN.eprj3 完成"}),
            "KAZE_CLEAN",
        )
        self.assertEqual(executor._target_project({"description": "无路径描述"}), "")


class StubEdaAdapter(EDAAdapter):
    def __init__(self, health_output: str):
        super().__init__({"name": "stub-easyeda"}, "stub-exe", None)
        self.health_output = health_output
        self.calls: list[list[str]] = []

    def available(self):
        return True, ""

    def _resolved_exe(self):
        return "stub-exe"

    def _exec(self, exe, args, timeout):
        self.calls.append(list(args))
        if args == ["health"]:
            return 0, self.health_output, ""
        return 0, "action ok", ""


def _health_json(project_name: str) -> str:
    payload = {"status": "found", "found": {"raw": {"windows": [
        {"context": {"projectName": project_name}}]}}}
    return json.dumps(payload, ensure_ascii=False) + "\n✓ connector 1 个窗口已连接"


class EdaProjectGuardTests(unittest.TestCase):
    def test_mismatched_project_is_blocked_before_action(self):
        adapter = StubEdaAdapter(_health_json("AI任务工作台-连接验证"))
        req = AdapterRequest(capability="eda", prompt="", meta={
            "eda_args": ["project", "info"], "eda_project": "KAZE_CLEAN_和风清音"})
        res = adapter.run(req)
        self.assertFalse(res.ok)
        self.assertIn("不是任务目标工程", res.error)
        self.assertIn("KAZE_CLEAN_和风清音", res.error)
        self.assertEqual(adapter.calls, [["health"]])

    def test_matching_project_runs_action(self):
        adapter = StubEdaAdapter(_health_json("KAZE_CLEAN_和风清音"))
        req = AdapterRequest(capability="eda", prompt="", meta={
            "eda_args": ["project", "info"], "eda_project": "KAZE_CLEAN_和风清音"})
        res = adapter.run(req)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(adapter.calls, [["health"], ["project", "info"]])

    def test_no_target_project_skips_guard(self):
        adapter = StubEdaAdapter(_health_json("任何工程"))
        req = AdapterRequest(capability="eda", prompt="", meta={"eda_args": ["project", "info"]})
        res = adapter.run(req)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(adapter.calls, [["project", "info"]])


if __name__ == "__main__":
    unittest.main()

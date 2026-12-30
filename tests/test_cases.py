"""Phase 3.2：案例库检索与 planner 参考输入（参考非证据）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api import ApiError, build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.orchestration import planner  # noqa: E402
from workbench.services import cases  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_cases_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


class FakeRegistry:
    def __init__(self, ok=False):
        self.prompts: list[str] = []
        self.metas: list[dict] = []
        self.ok = ok

    def run(self, capability, req, **kw):
        self.prompts.append(req.prompt)
        self.metas.append(dict(req.meta))
        if self.ok:
            return SimpleNamespace(ok=True, text='{"summary":"ok","subtasks":[]}', error="")
        return SimpleNamespace(ok=False, error="fake")


class CatalogTests(unittest.TestCase):
    def test_bundled_catalog_available(self):
        wb = make_wb()
        info = cases.catalog_info(wb.db)
        self.assertTrue(info["available"])
        self.assertEqual(info["count"], 802)
        self.assertEqual(info["error"], "")
        self.assertTrue(info["path"].endswith("cases_catalog.json"))

    def test_search_returns_relevant(self):
        wb = make_wb()
        hits = cases.search_cases(wb.db, "做一个 12V 转 5V 电源板，输出 5V/1A", limit=5)
        self.assertTrue(hits)
        self.assertLessEqual(len(hits), 5)
        self.assertTrue(any("电源" in h["title"] or "电源" in " ".join(h["keywords"]) for h in hits))
        scores = [h["score"] for h in hits]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for h in hits:
            self.assertIn("id", h)
            self.assertIn("title", h)
            self.assertIn("archive", h)

    def test_search_limit_and_empty(self):
        wb = make_wb()
        self.assertEqual(len(cases.search_cases(wb.db, "电源", limit=2)), 2)
        self.assertEqual(cases.search_cases(wb.db, "写一份竞品调研纪要"), [])
        self.assertEqual(cases.search_cases(wb.db, "的 了 和"), [])
        self.assertEqual(cases.search_cases(wb.db, ""), [])
        # limit 越界收敛到 1..10
        self.assertEqual(len(cases.search_cases(wb.db, "电源", limit=999)), cases.MAX_LIMIT)

    def test_is_eda_task(self):
        wb = make_wb()
        eda_team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        self.assertTrue(cases.is_eda_task(wb.db, {"team_id": eda_team["id"], "title": "x", "description": "y"}))
        self.assertTrue(cases.is_eda_task(wb.db, {"team_id": None, "title": "画一块电源板", "description": ""}))
        self.assertTrue(cases.is_eda_task(wb.db, {"team_id": None, "title": "x", "description": "需要出 PCB 和 Gerber"}))
        self.assertFalse(cases.is_eda_task(wb.db, {"team_id": None, "title": "写一份竞品调研纪要", "description": "不涉及硬件"}))

    def test_invalid_explicit_catalog_degrades(self):
        wb = make_wb()
        bad = Path(tempfile.mkdtemp(prefix="wb_cases_bad_")) / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        wb.db.setting_set("cases", {"catalog_path": str(bad)})
        info = cases.catalog_info(wb.db)
        self.assertFalse(info["available"])
        self.assertIn("格式无效", info["error"])
        self.assertEqual(cases.search_cases(wb.db, "电源"), [])


class PlannerReferenceTests(unittest.TestCase):
    def _eda_task(self, wb):
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        task = {"id": "task_x", "title": "做一个 12V 转 5V 电源板", "description": "输出 5V/1A，含原理图与 PCB",
                "team_id": team["id"]}
        spec = {"goal": "12V 转 5V 电源板"}
        return task, spec

    def test_planner_injects_reference_prompt_and_plan(self):
        wb = make_wb()
        task, spec = self._eda_task(wb)
        reg = FakeRegistry()
        plan, _res = planner.run_plan(reg, wb.db, task, spec, "")
        self.assertTrue(plan["references"])
        self.assertTrue(all(r["note"] == "参考非证据" for r in plan["references"]))
        self.assertIn("参考非证据", plan["references_note"])
        self.assertIn("参考案例", reg.prompts[0])
        self.assertIn("参考非证据", reg.prompts[0])
        self.assertTrue(reg.metas[0]["case_references"])
        # 兜底方案也带参考案例
        self.assertTrue(any("电源" in r["title"] for r in plan["references"]))

    def test_non_eda_task_has_no_references(self):
        wb = make_wb()
        task = {"id": "task_y", "title": "写一份竞品调研纪要", "description": "调研三款产品", "team_id": None}
        reg = FakeRegistry()
        plan, _res = planner.run_plan(reg, wb.db, task, {"goal": "竞品调研纪要"}, "")
        self.assertEqual(plan["references"], [])
        self.assertNotIn("参考非证据", reg.prompts[0])
        self.assertNotIn("references_note", plan)

    def test_model_parsed_plan_keeps_references(self):
        wb = make_wb()
        task, spec = self._eda_task(wb)

        class OkRegistry(FakeRegistry):
            def run(self, capability, req, **kw):
                self.prompts.append(req.prompt)
                self.metas.append(dict(req.meta))
                text = ('{"summary":"方案","subtasks":[{"title":"需求规格","description":"d","capability":"text",'
                        '"role":"需求监理","deliverable":"规格书","acceptance":"a","depends_on":[]}]}')
                return SimpleNamespace(ok=True, text=text, error="")

        reg = OkRegistry(ok=True)
        plan, _res = planner.run_plan(reg, wb.db, task, spec, "")
        self.assertEqual(plan["summary"], "方案")
        self.assertEqual(len(plan["subtasks"]), 1)
        self.assertTrue(plan["references"])
        self.assertIn("参考非证据", reg.prompts[0])

    def test_task_detail_plan_has_references(self):
        wb = make_wb()
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        t = wb.submit("做一个 12V 转 5V 电源板", "输出 5V/1A，含原理图与 PCB。", team_id=team["id"])
        t = wb.approve(t["id"])
        detail = wb.task_detail(t["id"])
        refs = (detail["plan"] or {}).get("references") or []
        self.assertTrue(refs)
        self.assertTrue(all(r.get("note") == "参考非证据" for r in refs))

    def test_api_cases_search_and_library(self):
        wb = make_wb()
        router = build_router(wb)
        routes = router.routes()
        self.assertIn(("GET", "/api/cases"), routes)
        self.assertIn(("GET", "/api/cases/library"), routes)
        status, data = router.dispatch("GET", "/api/cases/library")
        self.assertEqual(status, 200)
        self.assertEqual(data["library"]["count"], 802)
        status, data = router.dispatch("GET", "/api/cases", query={"q": "电源", "limit": "3"})
        self.assertEqual(status, 200)
        self.assertEqual(len(data["cases"]), 3)
        status, data = router.dispatch("GET", "/api/cases", query={"q": "写一份竞品调研纪要"})
        self.assertEqual(data["cases"], [])
        with self.assertRaises(ApiError) as ctx:
            router.dispatch("GET", "/api/cases", query={"q": "电源", "limit": "abc"})
        self.assertEqual(ctx.exception.status, 400)


if __name__ == "__main__":
    unittest.main()

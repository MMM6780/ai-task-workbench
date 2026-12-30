"""Phase 2.5：轻量知识库（文件文本抽取、挂载/删除、上下文注入、API）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.api import ApiError, build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.orchestration import executor, intake, planner  # noqa: E402
from workbench.services import knowledge  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_know_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


def _pdf_with_text(text: str) -> bytes:
    stream = zlib.compress(("BT (" + text + ") Tj ET").encode("latin-1"))
    return b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n%%EOF"


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb_know_files_"))

    def test_text_and_markdown(self):
        md = self.tmp / "spec.md"
        md.write_text("# 标题\n内容", encoding="utf-8")
        r = knowledge.extract_text(str(md))
        self.assertEqual(r["kind"], "markdown")
        self.assertEqual(r["content"], "# 标题\n内容")
        self.assertEqual(r["char_count"], len("# 标题\n内容"))
        self.assertEqual(r["truncated"], 0)
        self.assertIsNone(r["error"])
        txt = self.tmp / "a.json"
        txt.write_text('{"k":1}', encoding="utf-8")
        self.assertEqual(knowledge.extract_text(str(txt))["kind"], "text")

    def test_unsupported_and_missing(self):
        exe = self.tmp / "x.bin"
        exe.write_bytes(b"\x00\x01")
        self.assertIn("不支持", knowledge.extract_text(str(exe))["error"])
        self.assertIn("不存在", knowledge.extract_text(str(self.tmp / "nope.md"))["error"])

    def test_truncation(self):
        big = self.tmp / "big.txt"
        big.write_text("x" * (knowledge.MAX_CHARS + 100), encoding="utf-8")
        r = knowledge.extract_text(str(big))
        self.assertEqual(len(r["content"]), knowledge.MAX_CHARS)
        self.assertEqual(r["truncated"], 1)
        self.assertEqual(r["char_count"], knowledge.MAX_CHARS + 100)

    def test_oversize_file_rejected(self):
        big = self.tmp / "huge.txt"
        big.write_text("x" * (knowledge.MAX_FILE_BYTES + 10), encoding="utf-8")
        r = knowledge.extract_text(str(big))
        self.assertIn("2MB", r["error"])
        self.assertEqual(r["content"], "")

    def test_pdf_extract_and_scanned_error(self):
        pdf = self.tmp / "doc.pdf"
        pdf.write_bytes(_pdf_with_text("Hello Knowledge"))
        r = knowledge.extract_text(str(pdf))
        self.assertEqual(r["kind"], "pdf")
        self.assertEqual(r["content"], "Hello Knowledge")
        scanned = self.tmp / "scan.pdf"
        scanned.write_bytes(b"%PDF-1.4\nno text here\n%%EOF")
        r2 = knowledge.extract_text(str(scanned))
        self.assertIn("PDF", r2["error"])


class KnowledgeDbTests(unittest.TestCase):
    def test_add_list_delete_context(self):
        wb = make_wb()
        task = wb.submit("知识库测试", "根据资料完成任务")
        tid = task["id"]
        f = Path(tempfile.mkdtemp(prefix="wb_know_db_")) / "notes.md"
        f.write_text("PCB 线宽规则：0.2mm 以上", encoding="utf-8")
        item = wb.add_knowledge(tid, str(f))
        self.assertIsNone(item["error"])
        self.assertEqual(item["name"], "notes.md")
        self.assertNotIn("content", item)
        items = wb.list_knowledge(tid)
        self.assertEqual(len(items), 1)
        ctx = knowledge.knowledge_context(wb.db, tid)
        self.assertIn("参考资料（知识库", ctx)
        self.assertIn("PCB 线宽规则", ctx)
        # 详情里带 knowledge 列表
        detail = wb.task_detail(tid)
        self.assertEqual(len(detail["knowledge"]), 1)
        wb.delete_knowledge(tid, item["id"])
        self.assertEqual(wb.list_knowledge(tid), [])
        self.assertEqual(knowledge.knowledge_context(wb.db, tid), "")
        with self.assertRaises(LookupError):
            wb.delete_knowledge(tid, item["id"])
        with self.assertRaises(LookupError):
            wb.add_knowledge("task_missing", str(f))

    def test_failed_extract_stored_but_not_injected(self):
        wb = make_wb()
        tid = wb.submit("失败抽取", "x")["id"]
        bad = Path(tempfile.mkdtemp(prefix="wb_know_bad_")) / "x.bin"
        bad.write_bytes(b"\x00")
        item = wb.add_knowledge(tid, str(bad))
        self.assertIn("不支持", item["error"])
        self.assertEqual(knowledge.knowledge_context(wb.db, tid), "")

    def test_context_total_cap(self):
        wb = make_wb()
        tid = wb.submit("总量上限", "x")["id"]
        d = Path(tempfile.mkdtemp(prefix="wb_know_cap_"))
        for i in range(3):
            p = d / f"p{i}.txt"
            p.write_text("A" * 15000, encoding="utf-8")
            wb.add_knowledge(tid, str(p))
        ctx = knowledge.knowledge_context(wb.db, tid, max_total=20000)
        self.assertLessEqual(ctx.count("A"), 20000)
        self.assertEqual(ctx.count("### 参考资料："), 2)
        self.assertEqual(sum(name in ctx for name in ("p0.txt", "p1.txt", "p2.txt")), 2)


class PromptInjectionTests(unittest.TestCase):
    def _ctx(self):
        wb = make_wb()
        task = wb.submit("注入测试", "需求描述")
        tid = task["id"]
        f = Path(tempfile.mkdtemp(prefix="wb_know_inj_")) / "ctx.md"
        f.write_text("唯一知识标记 KNOW-MARK-42", encoding="utf-8")
        wb.add_knowledge(tid, str(f))
        return wb, wb.get_task(tid), tid

    def test_executor_prompt_includes_context(self):
        wb, task, tid = self._ctx()
        st = {"title": "子任务", "description": "d", "assigned_role": "执行者", "deliverable": "x", "acceptance": "y", "sort_order": 1}
        _meta, prompt = executor._build_prompt_meta(task, st, [], wb.db)
        self.assertIn("KNOW-MARK-42", prompt)
        _meta2, prompt2 = executor._build_prompt_meta(task, st, [])
        self.assertNotIn("KNOW-MARK-42", prompt2)

    def test_intake_and_planner_include_context(self):
        wb, task, tid = self._ctx()

        class FakeRegistry:
            def __init__(self):
                self.prompts = []

            def run(self, capability, req, **kw):
                self.prompts.append(req.prompt)
                return SimpleNamespace(ok=False, error="fake")

        reg = FakeRegistry()
        intake.run_intake(reg, task, "", wb.db)
        planner.run_plan(reg, wb.db, task, {"goal": "g"}, "")
        self.assertEqual(len(reg.prompts), 2)
        for p in reg.prompts:
            self.assertIn("KNOW-MARK-42", p)


class KnowledgeApiTests(unittest.TestCase):
    def test_routes(self):
        wb = make_wb()
        router = build_router(wb)
        tid = wb.submit("API 知识库", "x")["id"]
        f = Path(tempfile.mkdtemp(prefix="wb_know_api_")) / "k.txt"
        f.write_text("hello knowledge", encoding="utf-8")
        status, data = router.dispatch("GET", f"/api/tasks/{tid}/knowledge")
        self.assertEqual(status, 200)
        self.assertEqual(data["items"], [])
        status, data = router.dispatch("POST", f"/api/tasks/{tid}/knowledge", body={"path": str(f)})
        self.assertTrue(data["ok"])
        item_id = data["item"]["id"]
        self.assertEqual(len(data["items"]), 1)
        status, data = router.dispatch("GET", f"/api/tasks/{tid}")
        self.assertEqual(len(data["task"]["knowledge"]), 1)
        status, data = router.dispatch("DELETE", f"/api/tasks/{tid}/knowledge/{item_id}")
        self.assertEqual(data["items"], [])
        with self.assertRaises(ApiError):
            router.dispatch("POST", f"/api/tasks/{tid}/knowledge", body={})
        with self.assertRaises(ApiError):
            router.dispatch("POST", "/api/tasks/task_missing/knowledge", body={"path": str(f)})


if __name__ == "__main__":
    unittest.main()

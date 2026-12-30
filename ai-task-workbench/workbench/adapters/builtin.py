"""本地兜底文本引擎（builtin）：不联网、不耗 Key，按 kind 输出确定性的结构化内容。

定位：没有配置任何外部模型时的“能跑通闭环”的底座，以及测试夹具。
所有输出都会明确标注来自本地兜底引擎，不会被冒充成外部大模型的结果。
"""
from __future__ import annotations

import json
import re

from .base import Adapter, AdapterRequest, AdapterResult

_MARK = "（本地兜底引擎生成，未调用外部模型）"


class BuiltinAdapter(Adapter):
    adapter_type = "builtin"
    needs_key = False

    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:
        kind = req.meta.get("kind", "chat")
        handler = getattr(self, f"_kind_{kind}", None)
        if handler is None:
            text = f"[本地兜底引擎] 已收到指令，按提示输出占位内容：{req.prompt[:600]}"
            return AdapterResult(True, text, tokens_in=max(1, len(req.prompt) // 4), tokens_out=max(1, len(text) // 4))
        if kind == "execute":
            text = handler(req.meta)
        else:
            text = json.dumps(handler(req.meta), ensure_ascii=False)
        return AdapterResult(True, text, tokens_in=max(1, len(req.prompt) // 4), tokens_out=max(1, len(text) // 4))

    # ---------- 意图理解 ----------
    def _kind_intake(self, meta: dict) -> dict:
        desc = (meta.get("description") or "").strip()
        title = (meta.get("title") or "").strip() or desc[:20] or "未命名需求"
        sentences = [s.strip() for s in re.split(r"[。；;\n]+", desc) if s.strip()]

        deliverables = [s for s in sentences if any(k in s for k in ("交付", "产出", "输出", "生成", "写", "做", "画", "设计"))]
        if not deliverables:
            deliverables = [f"按需求说明交付「{title}」的最终结果文档"]
        constraints = [s for s in sentences if any(k in s for k in ("不要", "不能", "必须", "限制", "预算", "以内", "字数", "风格", "避免"))]

        return {
            "restatement": f"我理解您想要的是：{'；'.join(sentences[:2]) or desc}。以下按 {max(1, len(sentences))} 句原始需求整理成可验收条目。",
            "goal": sentences[0] if sentences else desc,
            "deliverables": [{"name": _brief(d), "detail": d} for d in deliverables],
            "constraints": constraints,
            "acceptance": [
                "逐条回应交付物清单，不缺项",
                "关键结论给出依据或来源，不确定处明确标注，不编造",
                "结构清晰、用语通顺，可直接交付使用",
            ],
            "open_questions": [],
            "note": _MARK,
        }

    # ---------- 通用任务拆解（无团队模板时） ----------
    def _kind_plan(self, meta: dict) -> dict:
        spec = meta.get("spec") or {}
        goal = spec.get("goal") or meta.get("title") or "完成任务"
        roles = meta.get("roles") or []
        if roles:
            subtasks = []
            for i, role in enumerate(roles):
                outputs = role.get("output_artifacts") or []
                subtasks.append({
                    "title": f"{role.get('name')}：{outputs[0] if outputs else (role.get('duty') or '')[:16]}",
                    "description": f"{role.get('duty') or ''}。目标：{goal}",
                    "capability": role.get("capability") or "text",
                    "role": role.get("name") or "",
                    "deliverable": "、".join(outputs) if outputs else (role.get("duty") or ""),
                    "acceptance": f"满足角色职责：{role.get('duty') or ''}",
                    "depends_on": [i - 1] if i > 0 else [],
                })
            return {
                "summary": f"按「{meta.get('team') or '团队'}」编制拆为 {len(subtasks)} 个角色子任务，前一步产物交给下一步。",
                "subtasks": subtasks,
                "note": _MARK,
            }
        steps = [
            ("梳理要点与提纲", "提炼需求要点，列出结构提纲", "提纲文档", "提纲覆盖全部交付物"),
            ("撰写主体内容", "按提纲完成主体内容撰写", "初稿", "内容完整、可直接使用"),
            ("校对整理并定稿", "检查遗漏与表述，输出最终稿", "最终文档", "对照验收标准逐项自检"),
        ]
        subtasks = []
        for i, (title, desc, deliverable, acceptance) in enumerate(steps):
            subtasks.append({
                "title": title,
                "description": f"{desc}。目标：{goal}",
                "capability": "text",
                "role": "执行者",
                "deliverable": deliverable,
                "acceptance": acceptance,
                "depends_on": [i - 1] if i > 0 else [],
            })
        return {
            "summary": f"围绕「{goal}」拆为 {len(subtasks)} 个顺序执行的子任务，前一步产物作为后一步输入。",
            "subtasks": subtasks,
            "note": _MARK,
        }

    # ---------- 子任务执行 ----------
    def _kind_execute(self, meta: dict) -> str:
        title = meta.get("title") or "子任务"
        role = meta.get("role") or "执行者"
        upstream = meta.get("upstream") or []
        lines = [
            f"【{role} · {title}】",
            "",
            "一、任务说明",
            (meta.get("description") or title).strip(),
            "",
            "二、上游交接产物",
        ]
        if upstream:
            for item in upstream:
                lines.append(f"- {item.get('title')}：{_brief(item.get('result') or '', 120)}")
        else:
            lines.append("- （无上游输入，按需求规格书直接执行）")
        lines += [
            "",
            "三、本步产出",
            f"交付物：{meta.get('deliverable') or '结果文档'}",
            f"验收标准：{meta.get('acceptance') or '满足需求规格书'}",
            f"说明：{title} 已按上述要求完成结构化整理，可作为下游输入。{_MARK}",
        ]
        return "\n".join(lines)

    # ---------- 汇总 ----------
    def _kind_summarize(self, meta: dict) -> str:
        goal = meta.get("goal") or meta.get("title") or "本次需求"
        items = meta.get("subtasks") or []
        done = sum(1 for it in items if it.get("status") == "completed")
        lines = [
            f"围绕「{goal}」，{len(items)} 个子任务中已完成 {done} 个，结果汇总如下：",
            "",
        ]
        for i, it in enumerate(items, 1):
            lines.append(f"{i}. {it.get('title')}（{it.get('role') or '执行者'}）：{_brief(it.get('result') or '', 90)}")
        lines += ["", f"以上为本地兜底引擎的汇总说明。{_MARK}"]
        return "\n".join(lines)


def _brief(text: str, limit: int = 40) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= limit else text[: limit - 1] + "…"

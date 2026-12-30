"""意图理解：把自然语言需求转成结构化需求规格书（spec）。

输出结构：
{
  "restatement": "用『人话』复述的需求，第①道审批的确认对象",
  "goal": "一句话目标",
  "deliverables": [{"name": "...", "detail": "..."}],
  "constraints": ["..."],
  "acceptance": ["可逐项核对的验收标准"],
  "open_questions": ["需要 Boss 确认的问题"]
}
"""
from __future__ import annotations

import json

from ..adapters.base import AdapterRequest
from ..util import dumps, loads, truncate

SYSTEM = (
    "你是需求监理（意图理解）。把用户的自然语言需求转成结构化需求规格书，只输出 JSON，不要任何解释。\n"
    'JSON 结构：{"restatement":"复述","goal":"一句话目标","deliverables":[{"name":"名称","detail":"说明"}],'
    '"constraints":["约束"],"acceptance":["验收标准"],"open_questions":["待确认问题"]}\n'
    "要求：① 复述必须忠实原意，不添油加醋；② 交付物、验收标准要可逐项核对；③ 信息不足列入 open_questions，不编造。"
)


def run_intake(registry, task: dict, feedback: str = "", db=None) -> tuple[dict, object]:
    """调用文本能力做意图理解；非 JSON 输出按原文降级为复述。"""
    prompt_parts = [
        f"需求标题：{task.get('title') or '（未命名）'}",
        f"需求原文：{task.get('description') or ''}",
    ]
    if db is not None:
        try:
            from ..services.knowledge import knowledge_context
            ctx = knowledge_context(db, task["id"])
            if ctx:
                prompt_parts.append(ctx)
        except Exception:
            pass
    if feedback:
        prompt_parts.append(f"Boss 的补充意见（必须吸收）：{feedback}")
    req = AdapterRequest(
        capability="text",
        prompt="\n".join(prompt_parts),
        system=SYSTEM,
        meta={"kind": "intake", "title": task.get("title"), "description": task.get("description")},
        max_tokens=1200,
    )
    result = registry.run("text", req, task_id=task["id"], subtask_id=None)
    if not result.ok:
        spec = {
            "restatement": f"需求原文：{truncate(task.get('description') or '', 600)}",
            "goal": task.get("title") or "完成需求",
            "deliverables": [{"name": "需求约定的全部交付物", "detail": task.get("description") or ""}],
            "constraints": [],
            "acceptance": ["对照需求原文逐项核对"],
            "open_questions": [],
            "fallback": True,
            "note": f"文本引擎调用失败，已降级为原文复述：{truncate(result.error, 200)}",
        }
        return spec, result

    text = (result.text or "").strip()
    parsed = _parse_json(text)
    if isinstance(parsed, dict) and parsed.get("restatement"):
        parsed.setdefault("goal", task.get("title") or "")
        parsed.setdefault("deliverables", [])
        parsed.setdefault("constraints", [])
        parsed.setdefault("acceptance", [])
        parsed.setdefault("open_questions", [])
        return parsed, result
    # 非 JSON：整体当复述文本
    spec = {
        "restatement": text or (task.get("description") or ""),
        "goal": task.get("title") or "",
        "deliverables": [{"name": "需求约定的全部交付物", "detail": task.get("description") or ""}],
        "constraints": [],
        "acceptance": ["对照需求原文逐项核对"],
        "open_questions": [],
    }
    return spec, result


def _parse_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if "\n" in text:
            text = text.split("\n", 1)[1]
        text = text.rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except ValueError:
                return None
        return None

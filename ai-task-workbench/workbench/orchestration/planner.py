"""任务拆解（Plan）：需求规格 → 子任务列表，绑定能力与负责角色。

有团队模板时按团队角色编制拆分；无团队时用通用 3 步（梳理→撰写→定稿）。
子任务依赖以「序号」表达（depends_on: [0] 表示依赖第 1 个子任务），落库时转换为子任务 id。
"""
from __future__ import annotations

from ..adapters.base import AdapterRequest
from ..util import dumps, loads, truncate

SYSTEM = (
    "你是任务拆解规划师。把需求拆成顺序或并行可执行的子任务，只输出 JSON。\n"
    '{"summary":"方案说明","subtasks":[{"title":"子任务名","description":"做什么、做到什么程度",'
    '"capability":"text|eda|image|video|search","role":"负责角色","deliverable":"交付产物",'
    '"acceptance":"验收标准","depends_on":[依赖的子任务序号(从0起)],'
    '"eda_args":["easyeda CLI 参数数组（仅 capability=eda 时填）"],"verify_args":["写入后的回读校验参数数组"]}]}\n'
    "要求：子任务可独立验收；依赖关系无环；不编造需求里没有的交付物。\n"
    "eda 子任务规则：capability 为 eda 的子任务必须给出 eda_args（easyeda CLI 参数数组，不含 easyeda 本身），"
    "例如 [\"project\",\"info\"]、[\"doc\",\"ls\"]、[\"sch\",\"check\",\"--json\"]、[\"pcb\",\"drc\"]、"
    "[\"bom\",\"export\"]、[\"lib\",\"search\",\"关键词\"]；每个 eda 子任务只做一次具体动作；"
    "任何写入/修改工程的动作（place/route/add/delete/set/save 等）必须同时给出 verify_args（写入后回读校验命令，"
    "如 [\"sch\",\"check\",\"--json\"] 或 [\"pcb\",\"drc\"]）。团队编制里 role 的 tools 若限定了 easyeda 子命令范围，按该范围拆分。"
)


def load_team(db, team_id: int | None) -> dict | None:
    if not team_id:
        return None
    team = db.query_one("SELECT * FROM teams WHERE id = ?", (team_id,))
    if not team:
        return None
    roles = db.query("SELECT * FROM team_roles WHERE team_id = ? ORDER BY sort_order, id", (team_id,))
    for r in roles:
        r["input_artifacts"] = loads(r.get("input_artifacts_json"), []) or []
        r["output_artifacts"] = loads(r.get("output_artifacts_json"), []) or []
        r["tools"] = loads(r.get("tools_json"), []) or []
    team["roles"] = roles
    return team


def run_plan(registry, db, task: dict, spec: dict, feedback: str = "") -> tuple[dict, object]:
    team = load_team(db, task.get("team_id"))
    roles_meta = [
        {"role_key": r["role_key"], "name": r["name"], "duty": r["duty"], "capability": r["capability"],
         "output_artifacts": r["output_artifacts"], "input_artifacts": r["input_artifacts"],
         "tools": r.get("tools") or []}
        for r in (team or {}).get("roles", [])
    ]
    prompt_parts = [
        f"需求标题：{task.get('title')}",
        f"需求规格书：{dumps(spec)}",
    ]
    if roles_meta:
        prompt_parts.append(f"团队编制（按此角色分工拆分子任务）：{dumps(roles_meta)}")
    # Phase 3.2：EDA 任务检索案例库作为参考输入（标注「参考非证据」，不当作已核实事实）
    references: list[dict] = []
    try:
        from ..services import cases as case_lib
        references = case_lib.references_for_task(db, task, spec)
        if references:
            prompt_parts.append(case_lib.reference_prompt(references))
    except Exception:
        references = []
    try:
        from ..services.knowledge import knowledge_context
        ctx = knowledge_context(db, task["id"])
        if ctx:
            prompt_parts.append(ctx)
    except Exception:
        pass
    if feedback:
        prompt_parts.append(f"Boss 对方案的补充/修改意见（必须吸收）：{feedback}")
    req = AdapterRequest(
        capability="text",
        prompt="\n".join(prompt_parts),
        system=SYSTEM,
        meta={"kind": "plan", "spec": spec, "title": task.get("title"), "roles": roles_meta, "team": (team or {}).get("name", ""),
              "case_references": [r.get("id") for r in references]},
        max_tokens=4000,
    )
    result = registry.run("text", req, task_id=task["id"])
    if not result.ok:
        plan = _fallback_plan(task, spec, team, f"文本引擎调用失败：{truncate(result.error, 160)}")
        return _attach_references(plan, references), result

    parsed = _parse_json(result.text)
    if isinstance(parsed, dict) and parsed.get("subtasks"):
        subtasks = _normalize(parsed["subtasks"], roles_meta)
        if subtasks:
            plan = {"summary": parsed.get("summary") or "由模型生成的子任务方案", "subtasks": subtasks}
            return _attach_references(plan, references), result
    plan = _fallback_plan(task, spec, team, "模型输出无法解析为子任务 JSON，已用内置拆分规则")
    return _attach_references(plan, references), result


def _attach_references(plan: dict, references: list[dict]) -> dict:
    """把参考案例写进方案（始终带「参考非证据」标注；没有则写空列表便于界面判断）。"""
    plan["references"] = list(references or [])
    if plan["references"]:
        plan["references_note"] = "参考非证据：案例来自 easyeda-agent 案例库关键词检索，仅供启发，不当作已核实事实"
    return plan


def _parse_json(text: str):
    import json

    text = (text or "").strip()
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


def _str_list(value) -> list[str]:
    """把模型给的参数列表规范成字符串数组；字符串按空白切分，非法类型给空列表。"""
    if isinstance(value, str):
        value = value.split()
    if not isinstance(value, (list, tuple)):
        return []
    return [str(x).strip() for x in value if str(x).strip()]


def _normalize(raw_subtasks: list, roles_meta: list) -> list[dict]:
    out = []
    for i, item in enumerate(raw_subtasks):
        if not isinstance(item, dict) or not item.get("title"):
            continue
        deps = [int(d) for d in (item.get("depends_on") or []) if isinstance(d, (int, float)) and 0 <= int(d) < i]
        out.append({
            "title": str(item["title"]),
            "description": str(item.get("description") or item["title"]),
            "capability": str(item.get("capability") or "text"),
            "role": str(item.get("role") or ""),
            "deliverable": str(item.get("deliverable") or ""),
            "acceptance": str(item.get("acceptance") or ""),
            "depends_on": sorted(set(deps)),
            "eda_args": _str_list(item.get("eda_args")),
            "verify_args": _str_list(item.get("verify_args")),
        })
    return out


def _fallback_plan(task: dict, spec: dict, team: dict | None, note: str) -> dict:
    """确定性拆分：有团队按角色编制，无团队按通用 3 步。"""
    goal = spec.get("goal") or task.get("title") or "完成需求"
    subtasks: list[dict] = []
    if team and team.get("roles"):
        for i, role in enumerate(team["roles"]):
            outputs = role.get("output_artifacts") or []
            subtasks.append({
                "title": f"{role['name']}：{outputs[0] if outputs else role['duty'][:16]}",
                "description": f"{role['duty']}。目标：{goal}",
                "capability": role.get("capability") or "text",
                "role": role["name"],
                "deliverable": "、".join(outputs) if outputs else role["duty"],
                "acceptance": f"满足角色职责：{role['duty']}",
                "depends_on": [i - 1] if i > 0 else [],
                "eda_args": [],
                "verify_args": [],
            })
        summary = f"按「{team['name']}」编制拆为 {len(subtasks)} 个角色子任务，前一步产物交给下一步。"
    else:
        steps = [
            ("梳理要点与提纲", "提炼需求要点，列出结构提纲", "提纲文档", "提纲覆盖全部交付物"),
            ("撰写主体内容", "按提纲完成主体内容", "初稿", "内容完整、可直接使用"),
            ("校对整理并定稿", "检查遗漏与表述，输出最终稿", "最终文档", "对照验收标准逐项自检"),
        ]
        for i, (title, desc, deliverable, acceptance) in enumerate(steps):
            subtasks.append({
                "title": title,
                "description": f"{desc}。目标：{goal}",
                "capability": "text",
                "role": "执行者",
                "deliverable": deliverable,
                "acceptance": acceptance,
                "depends_on": [i - 1] if i > 0 else [],
                "eda_args": [],
                "verify_args": [],
            })
        summary = f"围绕「{goal}」拆为 {len(subtasks)} 个顺序子任务，前一步产物作为后一步输入。"
    return {"summary": summary, "subtasks": subtasks, "note": note}

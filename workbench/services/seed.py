"""内置种子数据：EDA 设计团队（7 角色）与默认能力提供方。

对应框架设计第 5 章「内置团队：EDA 设计团队」。
团队编制是模板：可在方案审批时增删角色，也可自行新建团队。
"""
from __future__ import annotations

import hashlib
import json

from ..db import Database
from ..util import now_iso

#: 内置 EDA 团队模板的基线来源与版本（跟随 easyeda-agent CLI 版本号记录；升级 skill 不会改动已落库的团队模板）
EDA_TEMPLATE_SOURCE = "easyeda-agent"
EDA_TEMPLATE_VERSION = "v1.28.0"

EDA_TEAM = {
    "name": "EDA 设计团队",
    "description": "从需求到制板文件的电子/PCB 设计团队：需求监理、方案架构、选型、原理图、PCB、质量评审、交付。",
    "roles": [
        {
            "role_key": "req_supervisor",
            "name": "需求监理",
            "duty": "把自然语言需求变成可验证的设计指标（功能、接口、供电、尺寸、成本、交期），并用「人话」复述确认",
            "capability": "text",
            "prompt": "你是需求监理。只做需求规格化：把所有未量化的描述转成可验证指标；不清楚的地方列为待确认项，不编造。输出：需求规格书。",
            "input_artifacts": ["Boss 原始需求"],
            "output_artifacts": ["需求规格书"],
        },
        {
            "role_key": "architect",
            "name": "方案架构师",
            "duty": "模块划分、关键电路方案、设计取舍与决策记录",
            "capability": "text",
            "prompt": "你是方案架构师。依据需求规格书给出模块划分、关键电路方案与取舍理由；记录被否决的备选方案及原因。输出：方案说明 + 决策清单。",
            "input_artifacts": ["需求规格书"],
            "output_artifacts": ["方案说明", "决策清单"],
        },
        {
            "role_key": "selector",
            "name": "选型工程师",
            "duty": "器件选型、候选表、封装/引脚现场核实、BOM",
            "capability": "eda",
            "tools": ["easyeda lib", "easyeda selection", "easyeda api"],
            "prompt": "你是选型工程师。器件参数与封装必须以现场库与快照核实，未核实的标注「待确认」并停下提问；不得凭案例或记忆编造引脚。输出：器件清单（BOM）。",
            "input_artifacts": ["方案说明", "决策清单"],
            "output_artifacts": ["器件清单（BOM）"],
        },
        {
            "role_key": "schematic",
            "name": "原理图工程师",
            "duty": "按数据契约生成/修改原理图并回读验证",
            "capability": "eda",
            "tools": ["easyeda sch", "easyeda doc", "easyeda call"],
            "prompt": "你是原理图工程师。每次写入后必须保存、重载、回读验证几何与网络，不能只凭成功回执交差；DRC/ERC 以原生结果为准。输出：原理图 + 检查记录。",
            "input_artifacts": ["器件清单（BOM）", "方案说明"],
            "output_artifacts": ["原理图", "检查记录"],
        },
        {
            "role_key": "pcb",
            "name": "PCB 工程师",
            "duty": "布局、布线、铺铜、规则配置与检查",
            "capability": "eda",
            "tools": ["easyeda pcb", "easyeda project", "easyeda doc", "easyeda call"],
            "prompt": "你是 PCB 工程师。布局布线后必须保存重载回读并跑原生 DRC；规则检查不通过要如实记录并返工。输出：PCB 文件 + 布局布线记录。",
            "input_artifacts": ["原理图", "检查记录"],
            "output_artifacts": ["PCB 文件", "布局布线记录"],
        },
        {
            "role_key": "qa_reviewer",
            "name": "质量评审员",
            "duty": "独立评审：规则检查、DRC/DFM 复查，不合格打回",
            "capability": "text",
            "tools": ["easyeda pcb", "easyeda plugin", "easyeda audit", "easyeda debug connector-logs"],
            "prompt": "你是独立质量评审员，不得由设计者兼任。只依据上游结构化产物与工具结果评审，逐项核对验收标准；发现不合格必须明确打回并说明返工点。输出：评审报告。",
            "input_artifacts": ["需求规格书", "方案说明", "原理图", "PCB 文件", "检查记录"],
            "output_artifacts": ["评审报告"],
        },
        {
            "role_key": "delivery",
            "name": "交付工程师",
            "duty": "交付图册、制板文件、外壳 STL、验收报告",
            "capability": "text",
            "tools": ["easyeda bom", "easyeda workflow", "easyeda project"],
            "prompt": "你是交付工程师。汇总全部产物为交付包清单与验收报告，逐项对应验收标准；缺失或未验证的项必须如实标注。输出：交付包 + 验收报告。",
            "input_artifacts": ["评审报告", "全部设计产物"],
            "output_artifacts": ["交付包", "验收报告"],
        },
    ],
}

# 无团队模板时的通用角色（兜底拆解用）
GENERIC_ROLES = [
    {"role_key": "executor", "name": "执行者", "duty": "按子任务说明完成内容产出", "capability": "text"},
]

RESEARCH_TEAM = {
    "name": "调研团队",
    "description": "检索 → 归纳 → 成稿：把一个问题拆成事实检索、要点归纳与结构化报告。",
    "roles": [
        {
            "role_key": "researcher",
            "name": "检索员",
            "duty": "围绕主题收集事实、来源与数据，标注出处；区分事实与推测",
            "capability": "search",
            "prompt": "你是检索员。列出需要查证的关键问题，逐条给出事实、来源与可信度；查不到的内容标注「未找到」，不得编造来源。输出：事实清单（含来源）。",
            "input_artifacts": ["Boss 原始需求"],
            "output_artifacts": ["事实清单（含来源）"],
        },
        {
            "role_key": "synthesizer",
            "name": "归纳员",
            "duty": "把事实清单整理成要点、对比与结论，指出分歧与证据缺口",
            "capability": "text",
            "prompt": "你是归纳员。基于上游事实清单提炼要点、对比不同来源、给出结论；证据不足处必须标注「证据不足」。输出：要点归纳。",
            "input_artifacts": ["事实清单（含来源）"],
            "output_artifacts": ["要点归纳"],
        },
        {
            "role_key": "writer",
            "name": "成稿员",
            "duty": "把要点归纳写成结构清晰、可直接交付的调研报告",
            "capability": "text",
            "prompt": "你是成稿员。依据要点归纳撰写调研报告：摘要、正文、结论与建议；所有引用保留来源。输出：调研报告。",
            "input_artifacts": ["要点归纳", "事实清单（含来源）"],
            "output_artifacts": ["调研报告"],
        },
    ],
}

CONTENT_TEAM = {
    "name": "内容团队",
    "description": "选题 → 撰稿 → 审校：把素材变成可发布的文章、脚本或文案。",
    "roles": [
        {
            "role_key": "topic_planner",
            "name": "选题策划",
            "duty": "确定目标读者、核心观点、切入点与内容结构大纲",
            "capability": "text",
            "prompt": "你是选题策划。明确目标读者、核心观点与差异化角度，给出内容大纲与各段要点。输出：选题与大纲。",
            "input_artifacts": ["Boss 原始需求"],
            "output_artifacts": ["选题与大纲"],
        },
        {
            "role_key": "copywriter",
            "name": "撰稿人",
            "duty": "按大纲写成完整初稿，语言风格与受众匹配",
            "capability": "text",
            "prompt": "你是撰稿人。严格按大纲写成完整初稿，标题、开头、正文、结尾齐全；不得留空或写「待补充」。输出：内容初稿。",
            "input_artifacts": ["选题与大纲"],
            "output_artifacts": ["内容初稿"],
        },
        {
            "role_key": "proofreader",
            "name": "审校员",
            "duty": "独立校对事实、逻辑、措辞与合规风险，给出修改后定稿",
            "capability": "text",
            "prompt": "你是独立审校员。逐段核对事实、逻辑与措辞，列出修改点并输出审校后的定稿；涉及承诺、数据、绝对化用语要特别标注。输出：审校意见 + 定稿。",
            "input_artifacts": ["内容初稿", "选题与大纲"],
            "output_artifacts": ["审校意见", "定稿"],
        },
    ],
}

DATA_TEAM = {
    "name": "数据分析团队",
    "description": "理解 → 处理 → 结论：把业务问题转化为可验证的数据结论与建议。",
    "roles": [
        {
            "role_key": "data_analyst",
            "name": "需求理解员",
            "duty": "把业务问题转成可量化的分析问题、指标口径与数据需求",
            "capability": "text",
            "prompt": "你是数据分析需求理解员。把业务问题拆成可量化的指标、口径、数据字段与假设，列出缺失数据。输出：分析需求说明。",
            "input_artifacts": ["Boss 原始需求"],
            "output_artifacts": ["分析需求说明"],
        },
        {
            "role_key": "data_processor",
            "name": "数据处理员",
            "duty": "清洗、计算、对比数据并给出计算过程，不编造数据",
            "capability": "text",
            "prompt": "你是数据处理员。依据分析需求说明进行清洗、汇总与计算，给出可复核的计算过程；数据缺失时如实标注，不得编造。输出：数据处理结果。",
            "input_artifacts": ["分析需求说明"],
            "output_artifacts": ["数据处理结果"],
        },
        {
            "role_key": "data_advisor",
            "name": "结论顾问",
            "duty": "从数据结果提炼结论、风险与可执行建议",
            "capability": "text",
            "prompt": "你是结论顾问。基于数据处理结果给出结论、风险提示与可执行建议，每条结论对应到数据依据。输出：结论与建议报告。",
            "input_artifacts": ["数据处理结果", "分析需求说明"],
            "output_artifacts": ["结论与建议报告"],
        },
    ],
}

BUILTIN_TEAMS = [EDA_TEAM, RESEARCH_TEAM, CONTENT_TEAM, DATA_TEAM]


def eda_template_hash(roles: list[dict]) -> str:
    """内置 EDA 团队模板指纹：角色关键字段（提示词/工具/产物）规范化后 sha256。"""
    payload = []
    for r in roles or []:
        payload.append({
            "role_key": r.get("role_key") or "",
            "name": r.get("name") or "",
            "capability": r.get("capability") or "",
            "prompt": r.get("prompt") or "",
            "tools": list(r.get("tools") or []),
            "input_artifacts": list(r.get("input_artifacts") or []),
            "output_artifacts": list(r.get("output_artifacts") or []),
        })
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _insert_team(db: Database, team: dict, now: str, template: dict | None = None) -> int:
    template = template or {}
    team_id = db.execute(
        """INSERT INTO teams (name, description, is_builtin, created_at,
           template_source, template_version, template_hash, template_meta_json)
           VALUES (?, ?, 1, ?, ?, ?, ?, ?)""",
        (team["name"], team["description"], now,
         template.get("source") or "", template.get("version") or "", template.get("hash") or "",
         json.dumps(template["meta"], ensure_ascii=False) if template.get("meta") is not None else None),
    )
    for i, role in enumerate(team["roles"]):
        db.execute(
            """INSERT INTO team_roles (team_id, role_key, name, duty, capability, prompt, tools_json,
               input_artifacts_json, output_artifacts_json, sort_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                team_id, role["role_key"], role["name"], role["duty"], role["capability"], role["prompt"],
                json.dumps(role.get("tools", []), ensure_ascii=False),
                json.dumps(role.get("input_artifacts", []), ensure_ascii=False),
                json.dumps(role.get("output_artifacts", []), ensure_ascii=False),
                i,
            ),
        )
    return team_id


def ensure_seed(db: Database) -> None:
    """幂等写入内置团队与默认提供方。"""
    now = now_iso()

    for team in BUILTIN_TEAMS:
        if not db.query_one("SELECT id FROM teams WHERE name = ?", (team["name"],)):
            template = None
            if team is EDA_TEAM:
                baseline = eda_template_hash(team["roles"])
                template = {
                    "source": EDA_TEMPLATE_SOURCE,
                    "version": EDA_TEMPLATE_VERSION,
                    "hash": baseline,
                    "meta": {"source": EDA_TEMPLATE_SOURCE, "version": EDA_TEMPLATE_VERSION,
                             "baseline_hash": baseline, "roles": len(team["roles"])},
                }
            _insert_team(db, team, now, template)
    _ensure_eda_template_meta(db)

    # 默认提供方
    if not db.query_one("SELECT id FROM providers WHERE capability = 'text' AND adapter = 'builtin'"):
        db.execute(
            """INSERT INTO providers (name, capability, adapter, config_json, needs_key, enabled, sort_order, created_at)
               VALUES ('本地兜底引擎', 'text', 'builtin', '{}', 0, 1, 900, ?)""",
            (now,),
        )
    if not db.query_one("SELECT id FROM providers WHERE capability = 'eda' AND adapter = 'eda'"):
        db.execute(
            """INSERT INTO providers (name, capability, adapter, config_json, needs_key, enabled, sort_order, created_at)
               VALUES ('EasyEDA 本机适配器', 'eda', 'eda', '{}', 0, 1, 10, ?)""",
            (now,),
        )

    # 默认用户（Boss）
    if not db.query_one("SELECT id FROM users WHERE name = 'boss'"):
        db.execute("INSERT INTO users (name, role, created_at) VALUES ('boss', 'boss', ?)", (now,))


def _ensure_eda_template_meta(db: Database) -> None:
    """旧库回填：给已存在的内置 EDA 团队补记模板基线来源/版本/指纹（绝不改动角色内容）。"""
    team = db.query_one("SELECT * FROM teams WHERE name = ? AND is_builtin = 1", (EDA_TEAM["name"],))
    if not team or (team.get("template_version") or "").strip():
        return
    rows = db.query("SELECT * FROM team_roles WHERE team_id = ? ORDER BY sort_order, id", (team["id"],))
    roles = []
    for r in rows:
        roles.append({
            "role_key": r.get("role_key") or "", "name": r.get("name") or "",
            "capability": r.get("capability") or "", "prompt": r.get("prompt") or "",
            "tools": json.loads(r.get("tools_json") or "[]"),
            "input_artifacts": json.loads(r.get("input_artifacts_json") or "[]"),
            "output_artifacts": json.loads(r.get("output_artifacts_json") or "[]"),
        })
    current = eda_template_hash(roles)
    baseline = eda_template_hash(EDA_TEAM["roles"])
    meta = {"source": EDA_TEMPLATE_SOURCE, "version": EDA_TEMPLATE_VERSION, "baseline_hash": baseline,
            "backfilled": True, "modified": current != baseline}
    db.execute(
        "UPDATE teams SET template_source = ?, template_version = ?, template_hash = ?, template_meta_json = ? WHERE id = ?",
        (EDA_TEMPLATE_SOURCE, EDA_TEMPLATE_VERSION, current, json.dumps(meta, ensure_ascii=False), team["id"]),
    )

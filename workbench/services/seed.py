"""内置种子数据：EDA 设计团队（7 角色）与默认能力提供方。

对应框架设计第 5 章「内置团队：EDA 设计团队」。
团队编制是模板：可在方案审批时增删角色，也可自行新建团队。
"""
from __future__ import annotations

import json

from ..db import Database
from ..util import now_iso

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
            "prompt": "你是选型工程师。器件参数与封装必须以现场库与快照核实，未核实的标注「待确认」并停下提问；不得凭案例或记忆编造引脚。输出：器件清单（BOM）。",
            "input_artifacts": ["方案说明", "决策清单"],
            "output_artifacts": ["器件清单（BOM）"],
        },
        {
            "role_key": "schematic",
            "name": "原理图工程师",
            "duty": "按数据契约生成/修改原理图并回读验证",
            "capability": "eda",
            "prompt": "你是原理图工程师。每次写入后必须保存、重载、回读验证几何与网络，不能只凭成功回执交差；DRC/ERC 以原生结果为准。输出：原理图 + 检查记录。",
            "input_artifacts": ["器件清单（BOM）", "方案说明"],
            "output_artifacts": ["原理图", "检查记录"],
        },
        {
            "role_key": "pcb",
            "name": "PCB 工程师",
            "duty": "布局、布线、铺铜、规则配置与检查",
            "capability": "eda",
            "prompt": "你是 PCB 工程师。布局布线后必须保存重载回读并跑原生 DRC；规则检查不通过要如实记录并返工。输出：PCB 文件 + 布局布线记录。",
            "input_artifacts": ["原理图", "检查记录"],
            "output_artifacts": ["PCB 文件", "布局布线记录"],
        },
        {
            "role_key": "qa_reviewer",
            "name": "质量评审员",
            "duty": "独立评审：规则检查、DRC/DFM 复查，不合格打回",
            "capability": "text",
            "prompt": "你是独立质量评审员，不得由设计者兼任。只依据上游结构化产物与工具结果评审，逐项核对验收标准；发现不合格必须明确打回并说明返工点。输出：评审报告。",
            "input_artifacts": ["需求规格书", "方案说明", "原理图", "PCB 文件", "检查记录"],
            "output_artifacts": ["评审报告"],
        },
        {
            "role_key": "delivery",
            "name": "交付工程师",
            "duty": "交付图册、制板文件、外壳 STL、验收报告",
            "capability": "text",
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


def ensure_seed(db: Database) -> None:
    """幂等写入内置团队与默认提供方。"""
    now = now_iso()

    existing = db.query_one("SELECT id FROM teams WHERE name = ?", (EDA_TEAM["name"],))
    if not existing:
        team_id = db.execute(
            "INSERT INTO teams (name, description, is_builtin, created_at) VALUES (?, ?, 1, ?)",
            (EDA_TEAM["name"], EDA_TEAM["description"], now),
        )
        for i, role in enumerate(EDA_TEAM["roles"]):
            db.execute(
                """INSERT INTO team_roles (team_id, role_key, name, duty, capability, prompt, tools_json,
                   input_artifacts_json, output_artifacts_json, sort_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    team_id, role["role_key"], role["name"], role["duty"], role["capability"], role["prompt"],
                    json.dumps([], ensure_ascii=False),
                    json.dumps(role["input_artifacts"], ensure_ascii=False),
                    json.dumps(role["output_artifacts"], ensure_ascii=False),
                    i,
                ),
            )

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

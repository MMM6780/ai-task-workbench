"""审批流状态机：阶段、审批关、驳回目标。

设计对应框架稿第 3 章：
① 提交确认 → ② 方案审批 → ③ 执行前确认 → ④ 结果验收 → 完成归档
每个审批关支持：通过 / 驳回（指定退回节点）/ 补充信息（原节点继续）/ 人工介入（暂停/恢复）。
"""
from __future__ import annotations

from dataclasses import dataclass

# ---------- 阶段常量 ----------
STAGE_INTAKE = "intake"                    # 意图理解中
STAGE_G1 = "g1_submit_confirm"             # ① 提交确认
STAGE_PLANNING = "planning"                # 拆解任务 / 生成方案中
STAGE_G2 = "g2_plan_approval"              # ② 方案审批
STAGE_EXEC_PLANNING = "exec_planning"      # 生成执行计划与预算中
STAGE_G3 = "g3_exec_confirm"               # ③ 执行前确认
STAGE_EXECUTING = "executing"              # 多 AI 协同执行与重试中
STAGE_G4 = "g4_result_acceptance"          # ④ 结果验收
STAGE_SUMMARIZING = "summarizing"          # 汇总结果与报告中
STAGE_COMPLETED = "completed"              # 完成归档
STAGE_CANCELLED = "cancelled"              # 已取消

# ---------- 任务状态常量 ----------
STATUS_RUNNING = "running"
STATUS_AWAITING = "awaiting_approval"
STATUS_PAUSED = "paused"
STATUS_BLOCKED = "blocked"
STATUS_COMPLETED = "completed"
STATUS_CANCELLED = "cancelled"


@dataclass(frozen=True)
class Gate:
    code: str
    index: int
    stage: str
    name: str
    hint: str


GATE_DEFS: dict[str, Gate] = {
    STAGE_G1: Gate("g1", 1, STAGE_G1, "提交确认", "AI 复述需求，确认理解是否一致（防 AI 自嗨）"),
    STAGE_G2: Gate("g2", 2, STAGE_G2, "方案审批", "确认任务拆解与方案（质量主闸门，可增删改）"),
    STAGE_G3: Gate("g3", 3, STAGE_G3, "执行前确认", "确认执行计划与预算（成本主闸门）"),
    STAGE_G4: Gate("g4", 4, STAGE_G4, "结果验收", "对照验收标准检查结果与证据"),
}
GATE_ORDER: list[str] = [STAGE_G1, STAGE_G2, STAGE_G3, STAGE_G4]
GATE_BY_CODE: dict[str, Gate] = {g.code: g for g in GATE_DEFS.values()}

# 审批通过后进入的处理阶段
NEXT_AFTER_APPROVE: dict[str, str] = {
    STAGE_G1: STAGE_PLANNING,
    STAGE_G2: STAGE_EXEC_PLANNING,
    STAGE_G3: STAGE_EXECUTING,
    STAGE_G4: STAGE_SUMMARIZING,
}

# 审批关 → 该关之前的「前置处理阶段」（驳回/补充信息后要从这里重做）
PRE_STAGE_BY_GATE: dict[str, str] = {
    STAGE_G1: STAGE_INTAKE,
    STAGE_G2: STAGE_PLANNING,
    STAGE_G3: STAGE_EXEC_PLANNING,
}

# 各审批关允许的驳回目标：target 值 → 描述。 "executing" 表示退回重新执行。
REJECT_TARGETS: dict[str, list[dict[str, str]]] = {
    STAGE_G1: [
        {"value": "intake", "label": "让 AI 重新理解需求"},
    ],
    STAGE_G2: [
        {"value": "g1", "label": "① 提交确认（改需求复述）"},
        {"value": "intake", "label": "重新理解需求"},
    ],
    STAGE_G3: [
        {"value": "g2", "label": "② 方案审批（重新拆解方案）"},
        {"value": "g1", "label": "① 提交确认（改需求复述）"},
    ],
    STAGE_G4: [
        {"value": "executing", "label": "重新执行子任务"},
        {"value": "g3", "label": "③ 执行前确认（重做执行计划）"},
        {"value": "g2", "label": "② 方案审批（重新拆解方案）"},
        {"value": "g1", "label": "① 提交确认（改需求复述）"},
    ],
}

# 驳回目标 → 设置到的前置处理阶段（随后 advance() 会重做并回到对应审批关）
REJECT_TARGET_TO_STAGE: dict[str, str] = {
    "intake": STAGE_INTAKE,
    "g1": STAGE_INTAKE,
    "g2": STAGE_PLANNING,
    "g3": STAGE_EXEC_PLANNING,
    "executing": STAGE_EXECUTING,
}

STAGE_LABELS: dict[str, str] = {
    STAGE_INTAKE: "意图理解中",
    STAGE_G1: "① 提交确认",
    STAGE_PLANNING: "方案生成中",
    STAGE_G2: "② 方案审批",
    STAGE_EXEC_PLANNING: "生成执行计划中",
    STAGE_G3: "③ 执行前确认",
    STAGE_EXECUTING: "执行中",
    STAGE_G4: "④ 结果验收",
    STAGE_SUMMARIZING: "汇总报告中",
    STAGE_COMPLETED: "已完成",
    STAGE_CANCELLED: "已取消",
}

STATUS_LABELS: dict[str, str] = {
    STATUS_RUNNING: "处理中",
    STATUS_AWAITING: "待审批",
    STATUS_PAUSED: "已暂停",
    STATUS_BLOCKED: "执行受阻",
    STATUS_COMPLETED: "已完成",
    STATUS_CANCELLED: "已取消",
}

TERMINAL_STAGES = {STAGE_COMPLETED, STAGE_CANCELLED}

# 阶段 → 进度步骤序号（1..5：四道审批关 + 完成）
PROGRESS_STEP: dict[str, int] = {
    STAGE_INTAKE: 0,
    STAGE_G1: 1,
    STAGE_PLANNING: 1,
    STAGE_G2: 2,
    STAGE_EXEC_PLANNING: 2,
    STAGE_G3: 3,
    STAGE_EXECUTING: 3,
    STAGE_G4: 4,
    STAGE_SUMMARIZING: 4,
    STAGE_COMPLETED: 5,
    STAGE_CANCELLED: 0,
}

APPROVAL_ACTIONS = ("approve", "reject", "supplement", "intervene", "resume")


def is_gate(stage: str | None) -> bool:
    return stage in GATE_DEFS


def gate_for_stage(stage: str | None) -> Gate | None:
    return GATE_DEFS.get(stage or "")


def gate_code(stage: str | None) -> str | None:
    gate = gate_for_stage(stage)
    return gate.code if gate else None

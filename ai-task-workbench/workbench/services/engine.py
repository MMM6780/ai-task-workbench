"""工作台核心门面：任务提交 → 四级审批 → 多 AI 协同执行 → 汇总交付。

审批流状态机（见 domain/stages.py）：
  intake → G1 提交确认 → planning → G2 方案审批 → exec_planning → G3 执行前确认
  → executing → G4 结果验收 → summarizing → completed

每个审批关支持：approve（通过）/ reject（指定回退目标）/ supplement（补充信息后重做本关前置）
/ intervene（暂停/恢复）。审批关的开关来自 settings.approval_template，关闭时自动通过并记审计。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from ..adapters.registry import Registry
from ..config import AppConfig
from ..db import Database
from ..domain import stages as S
from ..domain.templates import DEFAULT_APPROVAL_TEMPLATE, DEFAULT_PRICING
from ..security.vault import Vault
from ..util import dumps, loads, mask_secret, new_id, now_iso, truncate
from . import audit, seed, team_files, usage
from .layout import migrate_layout
from .eda_env import EdaEnvProbe
from .execution_policy import DEFAULTS as EXEC_DEFAULTS, execution_policy, save_execution_policy
from .notify import KIND_APPROVAL, KIND_COMPLETED, KIND_ERROR, KIND_TIMEOUT, Notifier
from ..orchestration import exec_planner, executor, intake, planner
from ..adapters.base import AdapterRequest


def _args_list(value) -> list[str]:
    """把 EDA 动作参数规范成字符串数组；字符串按空白切分，非法类型给空列表。"""
    if isinstance(value, str):
        value = value.split()
    if not isinstance(value, (list, tuple)):
        return []
    return [str(x).strip() for x in value if str(x).strip()]


class Workbench:
    def __init__(self, config: AppConfig | None = None):
        self.config = config or AppConfig()
        self.config.ensure_dirs()
        # 数据目录 v2 布局：旧平铺数据自动备份并迁移（config/layout.json 记录版本）
        self.layout = migrate_layout(self.config)
        self.db = Database(self.config.db_path)
        self.db.init_schema()
        self.vault = Vault(self.config.vault_key_path)
        # EDA 环境探测（CLI / daemon / 连接器），界面与执行链路共用同一份缓存
        self.eda_env = EdaEnvProbe(lambda: self.config.eda_executable)
        self.registry = Registry(self.db, self.config, self.vault, self.eda_env)
        seed.ensure_seed(self.db)
        # 团队模板文件夹投影：内置团队首次启动/升级后导出为 teams/<folder>/team.json + roles/*.md
        try:
            self.sync_all_team_folders()
        except Exception as exc:  # 投影失败不拦住程序启动，DB 仍是唯一事实源
            audit.log(self.db, "system", "team_export_error", "team", "startup", {"error": f"{type(exc).__name__}：{exc}"})
        self._ensure_settings()
        # 主动通知中心：到达审批关 / 任务完成 / 环节出错时写入并触发弹窗
        self.notifier = Notifier(self.db)
        # 上次意外退出（断电/杀进程）时停在半途的任务，启动时自动续跑
        try:
            self.recover_interrupted_tasks()
        except Exception as exc:  # 恢复失败不能拦住程序启动
            audit.log(self.db, "system", "recover_error", "task", "startup", {"error": f"{type(exc).__name__}：{exc}"})

    # ------------------------------------------------------------------ 设置
    def _ensure_settings(self):
        if self.db.setting_get("approval_template", None) is None:
            self.db.setting_set("approval_template", json.loads(json.dumps(DEFAULT_APPROVAL_TEMPLATE)))
        pricing = self.db.setting_get("pricing", None)
        merged = dict(DEFAULT_PRICING)
        merged["budget_limit_per_task"] = 0.0
        if isinstance(pricing, dict):
            merged.update(pricing)
        if merged != pricing:
            self.db.setting_set("pricing", merged)
        if self.db.setting_get("execution", None) is None:
            self.db.setting_set("execution", dict(EXEC_DEFAULTS))
        eda = self.db.setting_get("eda", None)
        if not isinstance(eda, dict):
            eda = {"executable": self.config.eda_executable}
            self.db.setting_set("eda", eda)
        exe = str(eda.get("executable") or "").strip()
        self.config.eda_executable = exe or "easyeda"

    # ------------------------------------------------------------------ 执行策略
    def get_execution_policy(self) -> dict:
        return execution_policy(self.db, self.config)

    def set_execution_policy(self, data: dict, operator: str = "boss") -> dict:
        saved = save_execution_policy(self.db, data or {})
        # 立即同步到运行时配置，下一次调度（含正在执行的任务的重试）即生效
        self.config.execution_concurrency = int(saved["concurrency"])
        self.config.max_attempts = int(saved["max_attempts"])
        self.config.max_calls_per_task = int(saved["max_calls_per_task"])
        audit.log(self.db, operator, "settings:execution", "settings", "execution", dict(saved))
        return saved

    # ------------------------------------------------------------------ EDA 环境
    def eda_settings(self) -> dict:
        return {"executable": self.config.eda_executable}

    def set_eda_settings(self, data: dict, operator: str = "boss") -> dict:
        """保存 easyeda 可执行文件路径并立即重新探测环境。"""
        exe = str((data or {}).get("executable") or "").strip() or "easyeda"
        if len(exe) > 500:
            raise ValueError("easyeda 可执行文件路径过长")
        self.db.setting_set("eda", {"executable": exe})
        self.config.eda_executable = exe
        audit.log(self.db, operator, "settings:eda", "settings", "eda", {"executable": exe})
        return self.eda_env.get(refresh=True)

    def get_eda_env(self, refresh: bool = False) -> dict:
        return self.eda_env.get(refresh=refresh)

    def approval_template(self) -> dict:
        return self.db.setting_get("approval_template", None) or json.loads(json.dumps(DEFAULT_APPROVAL_TEMPLATE))

    def gate_enabled(self, stage: str, task: dict | None = None) -> bool:
        """该审批关是否开启。任务级审批模板（来自任务模板）优先于全局设置。"""
        tmpl = loads((task or {}).get("approval_template_json"), None) or self.approval_template()
        return bool((tmpl.get("gates") or {}).get(stage, {}).get("enabled", True))

    # ------------------------------------------------------------------ 任务查询
    def get_task(self, task_id: str) -> dict | None:
        task = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if not task:
            return None
        task["spec"] = loads(task.pop("spec_json", None), None)
        task["plan"] = loads(task.pop("plan_json", None), None)
        task["exec_plan"] = loads(task.pop("exec_plan_json", None), None)
        task["report"] = loads(task.pop("report_json", None), None)
        task["approval_template"] = loads(task.pop("approval_template_json", None), None)
        task["paused"] = bool(task["paused"])
        task["stage_label"] = S.STAGE_LABELS.get(task["stage"], task["stage"] or "")
        task["status_label"] = S.STATUS_LABELS.get(task["status"], task["status"])
        task["progress"] = S.PROGRESS_STEP.get(task["stage"], 0)
        gate = S.gate_for_stage(task["stage"])
        task["gate"] = {"code": gate.code, "name": gate.name, "hint": gate.hint, "index": gate.index,
                        "reject_targets": S.REJECT_TARGETS.get(task["stage"], [])} if gate else None
        team = self.db.query_one("SELECT name FROM teams WHERE id = ?", (task["team_id"],)) if task.get("team_id") else None
        task["team_name"] = team["name"] if team else ""
        return task

    def list_tasks(self, limit: int = 100) -> list[dict]:
        return self.search_tasks(limit=limit)["tasks"]

    def search_tasks(self, q: str = "", status: str = "", limit: int = 100, offset: int = 0,
                     workspace_id: str = "") -> dict:
        """按关键字、状态与工作区筛选任务，带分页总数。"""
        try:
            self.check_timeouts()
        except Exception:
            pass
        limit = max(1, min(int(limit or 100), 500))
        offset = max(0, int(offset or 0))
        where = ["kind = 'requirement'"]
        params: list = []
        q = (q or "").strip()
        if q:
            like = f"%{q}%"
            where.append("(title LIKE ? OR description LIKE ? OR id LIKE ?)")
            params.extend([like, like, like])
        status = (status or "").strip()
        if status:
            where.append("status = ?")
            params.append(status)
        workspace_id = (workspace_id or "").strip()
        if workspace_id:
            where.append("workspace_id = ?")
            params.append(workspace_id)
        clause = " AND ".join(where)
        total_row = self.db.query_one(f"SELECT COUNT(*) AS n FROM tasks WHERE {clause}", params) or {"n": 0}
        rows = self.db.query(
            f"SELECT id, title, stage, status, paused, team_id, workspace_id, created_at, updated_at FROM tasks WHERE {clause} "
            "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        out = []
        for r in rows:
            r["stage_label"] = S.STAGE_LABELS.get(r["stage"], r["stage"] or "")
            r["status_label"] = S.STATUS_LABELS.get(r["status"], r["status"])
            r["progress"] = S.PROGRESS_STEP.get(r["stage"], 0)
            r["paused"] = bool(r["paused"])
            out.append(r)
        return {"tasks": out, "total": int(total_row["n"]), "limit": limit, "offset": offset}

    def subtasks(self, task_id: str) -> list[dict]:
        rows = self.db.query("SELECT * FROM tasks WHERE parent_id = ? AND kind = 'subtask' ORDER BY sort_order, id", (task_id,))
        for r in rows:
            r["depends_on"] = loads(r.pop("depends_on_json", None), []) or []
            r["eda_args"] = loads(r.pop("eda_args_json", None), []) or []
            r["verify_args"] = loads(r.pop("verify_args_json", None), []) or []
            r["evidence"] = loads(r.pop("evidence_json", None), None)
        return rows

    def task_detail(self, task_id: str) -> dict | None:
        task = self.get_task(task_id)
        if not task:
            return None
        task["subtasks"] = self.subtasks(task_id)
        task["approvals"] = self.db.query("SELECT * FROM approvals WHERE task_id = ? ORDER BY id", (task_id,))
        for a in task["approvals"]:
            a["payload"] = loads(a.pop("payload_json", None), None)
        task["executions"] = self.db.query("SELECT * FROM executions WHERE task_id = ? ORDER BY id DESC LIMIT 200", (task_id,))
        for e in task["executions"]:
            e["evidence"] = loads(e.pop("evidence_json", None), None)
        task["knowledge"] = self.list_knowledge(task_id)
        task["delivery"] = {"available": task["stage"] == S.STAGE_COMPLETED}
        task["audit"] = self.db.query(
            "SELECT * FROM audit_log WHERE entity_type = 'task' AND entity_id = ? ORDER BY id DESC LIMIT 100", (task_id,)
        )
        return task

    # ------------------------------------------------------------------ 提交
    def submit(self, title: str, description: str, team_id: int | None = None, operator: str = "boss",
               approval_template: dict | None = None, workspace_id: str = "default") -> dict:
        title = (title or "").strip() or (description or "").strip()[:24] or "未命名需求"
        now = now_iso()
        task_id = new_id("task")
        if approval_template is not None and not isinstance(approval_template, dict):
            raise ValueError("审批模板必须是对象")
        workspace_id = (workspace_id or "default").strip() or "default"
        if not (self.config.workspaces_dir / workspace_id).is_dir():
            raise ValueError(f"工作区不存在：{workspace_id}")
        self.db.execute(
            """INSERT INTO tasks (id, parent_id, kind, title, description, team_id, stage, status, paused,
               approval_template_json, workspace_id, created_at, updated_at)
               VALUES (?, NULL, 'requirement', ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)""",
            (task_id, title, description or "", team_id, S.STAGE_INTAKE, S.STATUS_RUNNING,
             json.dumps(approval_template, ensure_ascii=False) if approval_template is not None else None,
             workspace_id, now, now),
        )
        audit.log(self.db, operator, "submit", "task", task_id,
                  {"title": title, "team_id": team_id, "workspace_id": workspace_id})
        self._drive(task_id)
        return self.get_task(task_id)

    # ------------------------------------------------------------------ 审批动作
    def approve(self, task_id: str, opinion: str = "", operator: str = "boss") -> dict:
        task = self._require(task_id)
        stage = task["stage"]
        if not S.is_gate(stage):
            raise ValueError("当前阶段不是审批关，无法通过")
        if task["paused"]:
            raise ValueError("任务已暂停，请先恢复后再审批")
        if stage == S.STAGE_G3:
            # 成本主闸门：预估成本超过单任务预算上限 → 不通过，退回方案审批（G2）
            # 用当前设置里的单价与预算上限重新估算，保证闸门按最新价格生效
            ep = exec_planner.build_exec_plan(self.db, self.subtasks(task_id))
            self._set_task(task_id, exec_plan_json=json.dumps(ep, ensure_ascii=False))
            pricing = self.db.setting_get("pricing", {}) or {}
            limit = float(pricing.get("budget_limit_per_task", 0) or 0)
            est = float(ep.get("total_est_cost") or 0)
            if limit > 0 and est > limit:
                reason = f"预估成本 {est} 元超过单任务预算上限 {limit} 元"
                self._record_approval(task_id, stage, "reject", "g2", reason, "system")
                self._append_feedback(task_id, f"[预算闸门] {reason}，请缩减方案或调整预算后重试。")
                self._set_task(task_id, stage=S.STAGE_G2, status=S.STATUS_AWAITING, paused=0, error=None)
                audit.log(self.db, "system", "budget_blocked", "task", task_id,
                          {"est_cost": est, "limit": limit})
                self._notify_gate(self._require(task_id))
                out = self.get_task(task_id)
                out["budget_blocked"] = True
                return out
        self._record_approval(task_id, stage, "approve", None, opinion, operator)
        next_stage = S.NEXT_AFTER_APPROVE[stage]
        self._set_task(task_id, stage=next_stage, status=S.STATUS_RUNNING, paused=0)
        self._drive(task_id)
        out = self.get_task(task_id)
        out["budget_blocked"] = False
        return out

    def reject(self, task_id: str, target: str, opinion: str = "", operator: str = "boss") -> dict:
        task = self._require(task_id)
        stage = task["stage"]
        if not S.is_gate(stage):
            raise ValueError("当前阶段不是审批关，无法驳回")
        valid = {t["value"] for t in S.REJECT_TARGETS.get(stage, [])}
        if target not in valid:
            raise ValueError(f"驳回目标无效：{target}（可选：{'、'.join(sorted(valid)) or '无'}）")
        self._record_approval(task_id, stage, "reject", target, opinion, operator)
        new_stage = S.REJECT_TARGET_TO_STAGE[target]
        self._set_task(task_id, stage=new_stage, status=S.STATUS_RUNNING, paused=0)
        if opinion:
            self._append_feedback(task_id, f"[驳回至{target}] {opinion}")
        self._drive(task_id)
        return self.get_task(task_id)

    def supplement(self, task_id: str, opinion: str, operator: str = "boss") -> dict:
        task = self._require(task_id)
        stage = task["stage"]
        if not S.is_gate(stage):
            raise ValueError("当前阶段不是审批关，无法补充信息")
        if not (opinion or "").strip():
            raise ValueError("补充信息不能为空")
        self._record_approval(task_id, stage, "supplement", None, opinion, operator)
        self._append_feedback(task_id, f"[补充信息] {opinion.strip()}")
        # 重做本关的前置阶段：G1→重做意图理解，G2→重做方案，G3→重做执行计划，G4→重做汇总
        redo = {
            S.STAGE_G1: S.STAGE_INTAKE,
            S.STAGE_G2: S.STAGE_PLANNING,
            S.STAGE_G3: S.STAGE_EXEC_PLANNING,
            S.STAGE_G4: S.STAGE_SUMMARIZING,
        }[stage]
        self._set_task(task_id, stage=redo, status=S.STATUS_RUNNING, paused=0)
        self._drive(task_id)
        return self.get_task(task_id)

    def intervene(self, task_id: str, action: str, operator: str = "boss") -> dict:
        """人工介入：pause 暂停流水线 / resume 恢复继续。"""
        task = self._require(task_id)
        if task["stage"] in S.TERMINAL_STAGES:
            raise ValueError("任务已结束，无法介入")
        if action == "pause":
            if task["stage"] in S.GATE_DEFS:
                raise ValueError("任务正在等待审批，无需暂停；请直接审批或驳回")
            self._set_task(task_id, status=S.STATUS_PAUSED, paused=1)
            self._record_approval(task_id, task["stage"], "intervene", "pause", "", operator)
        elif action == "resume":
            if not task["paused"]:
                raise ValueError("任务未处于暂停状态")
            self._set_task(task_id, status=S.STATUS_RUNNING, paused=0)
            self._record_approval(task_id, task["stage"], "resume", None, "", operator)
            self._drive(task_id)
        else:
            raise ValueError("介入动作只能是 pause 或 resume")
        audit.log(self.db, operator, f"intervene:{action}", "task", task_id, {"stage": task["stage"]})
        return self.get_task(task_id)

    def cancel(self, task_id: str, opinion: str = "", operator: str = "boss") -> dict:
        task = self._require(task_id)
        if task["stage"] in S.TERMINAL_STAGES:
            raise ValueError("任务已结束，无法取消")
        self._record_approval(task_id, task["stage"] or "none", "cancel", None, opinion, operator)
        self._set_task(task_id, stage=S.STAGE_CANCELLED, status=S.STATUS_CANCELLED, paused=0)
        audit.log(self.db, operator, "cancel", "task", task_id, {"opinion": opinion})
        return self.get_task(task_id)

    def resume_task(self, task_id: str, operator: str = "boss") -> dict:
        """让受阻/暂停的任务继续往下走：清掉阻断标记后重新驱动状态机。"""
        task = self._require(task_id)
        if task["stage"] in S.TERMINAL_STAGES:
            raise ValueError("任务已结束，无法继续")
        if task["status"] not in (S.STATUS_BLOCKED, S.STATUS_PAUSED) and not task["paused"]:
            raise ValueError("任务当前没有受阻或暂停，无需继续")
        # 执行阶段遗留的失败子任务重置为待执行，让执行器按依赖重排；已成功的保留结果
        if task["stage"] == S.STAGE_EXECUTING:
            self.db.execute(
                "UPDATE tasks SET status = 'pending', error = NULL WHERE parent_id = ? AND kind = 'subtask' "
                "AND status IN ('blocked', 'running', 'failed')",
                (task_id,),
            )
        self._set_task(task_id, status=S.STATUS_RUNNING, paused=0, error=None)
        self._record_approval(task_id, task["stage"], "resume", None, "", operator)
        audit.log(self.db, operator, "resume_task", "task", task_id, {"stage": task["stage"]})
        self._drive(task_id)
        return self.task_detail(task_id) or self.get_task(task_id)

    def recover_interrupted_tasks(self) -> int:
        """启动时续跑：把上次意外退出时停在半途的任务重新驱动。

        只处理「要求」类任务且停在中间环节的；已暂停的（用户主动暂停）保持不动。
        """
        rows = self.db.query(
            "SELECT id, stage, paused, status FROM tasks WHERE kind = 'requirement' AND parent_id IS NULL "
            "AND stage IN (?, ?, ?, ?, ?)",
            (S.STAGE_INTAKE, S.STAGE_PLANNING, S.STAGE_EXEC_PLANNING, S.STAGE_EXECUTING, S.STAGE_SUMMARIZING),
        )
        resumed = 0
        for row in rows:
            if row.get("paused"):
                continue
            # 只在「运行中」或「执行阶段被阻断」时才自动续跑；其它受阻状态留给人工处理
            if row.get("status") == S.STATUS_BLOCKED and row.get("stage") != S.STAGE_EXECUTING:
                continue
            self._set_task(row["id"], status=S.STATUS_RUNNING, error=None)
            audit.log(self.db, "system", "recover_resume", "task", row["id"], {"stage": row.get("stage")})
            try:
                self._drive(row["id"])
            except Exception as exc:
                self._set_task(row["id"], status=S.STATUS_BLOCKED, error=f"恢复失败：{type(exc).__name__}：{exc}")
                audit.log(self.db, "system", "recover_resume_error", "task", row["id"],
                          {"error": f"{type(exc).__name__}：{exc}"})
                continue
            resumed += 1
        return resumed

    # ------------------------------------------------------------------ 驱动状态机
    def _drive(self, task_id: str) -> None:
        """推进任务直到抵达一个审批关或终态。"""
        guard = 0
        while True:
            guard += 1
            if guard > 60:
                cur = self._require(task_id)
                err = cur.get("error") or "状态机推进次数超限，可能存在循环"
                self._set_task(task_id, status=S.STATUS_BLOCKED, error=err)
                self._notify_blocked(task_id, err)
                return
            task = self._require(task_id)
            if task["paused"] or task["stage"] in S.TERMINAL_STAGES:
                return
            # 已受阻（等待人工处理）的任务不能再往前推，否则会在同一环节反复重跑
            if task["status"] == S.STATUS_BLOCKED:
                return
            stage = task["stage"]
            if S.is_gate(stage):
                if self.gate_enabled(stage, task):
                    if task["status"] != S.STATUS_AWAITING:
                        self._set_task(task_id, status=S.STATUS_AWAITING)
                    # 到达审批关即主动推送（同一条未读通知由 Notifier 去重）
                    self._notify_gate(task)
                    return
                # 审批关被关闭 → 自动通过并留痕
                self._record_approval(task_id, stage, "auto_approve", None, "该审批关已关闭，自动通过", "system")
                self._set_task(task_id, stage=S.NEXT_AFTER_APPROVE[stage], status=S.STATUS_RUNNING)
                continue
            try:
                if stage == S.STAGE_INTAKE:
                    self._do_intake(task)
                elif stage == S.STAGE_PLANNING:
                    self._do_planning(task)
                elif stage == S.STAGE_EXEC_PLANNING:
                    self._do_exec_planning(task)
                elif stage == S.STAGE_EXECUTING:
                    self._do_executing(task)
                elif stage == S.STAGE_SUMMARIZING:
                    self._do_summarizing(task)
                else:
                    raise RuntimeError(f"未知阶段：{stage}")
            except Exception as exc:  # 单步失败 → 受阻，保留现场
                self._set_task(task_id, status=S.STATUS_BLOCKED, error=f"{type(exc).__name__}：{exc}")
                audit.log(self.db, "system", "stage_error", "task", task_id, {"stage": stage, "error": f"{type(exc).__name__}：{exc}"})
                self._notify_blocked(task_id, f"{type(exc).__name__}：{exc}", stage=stage)
                return

    # ------------------------------------------------------------------ 各阶段处理
    def _do_intake(self, task: dict):
        spec, _res = intake.run_intake(self.registry, task, task.get("feedback") or "", self.db)
        self._set_task(task["id"], spec_json=json.dumps(spec, ensure_ascii=False),
                       stage=S.STAGE_G1, status=S.STATUS_AWAITING, error=None)
        audit.log(self.db, "system", "intake_done", "task", task["id"], {"goal": truncate(spec.get("goal") or "", 120)})

    def _do_planning(self, task: dict):
        # _require 返回原始 DB 行（spec_json），测试里也可能传已解析的 spec
        spec = loads(task.get("spec_json"), None) or task.get("spec") or {}
        plan, _res = planner.run_plan(self.registry, self.db, task, spec, task.get("feedback") or "")
        plan_json = json.dumps(plan, ensure_ascii=False)
        self._set_task(task["id"], plan_json=plan_json, stage=S.STAGE_G2, status=S.STATUS_AWAITING, error=None)
        # 子任务落库：depends_on 序号 → 子任务 id
        self.db.execute("DELETE FROM tasks WHERE parent_id = ? AND kind = 'subtask'", (task["id"],))
        ids: list[str] = []
        now = now_iso()
        for i, st in enumerate(plan.get("subtasks") or []):
            sid = new_id("sub")
            ids.append(sid)
        for i, st in enumerate(plan.get("subtasks") or []):
            dep_ids = [ids[d] for d in (st.get("depends_on") or []) if isinstance(d, int) and 0 <= d < len(ids) and d != i]
            self.db.execute(
                """INSERT INTO tasks (id, parent_id, kind, title, description, capability, assigned_role,
                   depends_on_json, deliverable, acceptance, sort_order, status, workspace_id,
                   eda_args_json, verify_args_json, created_at, updated_at)
                   VALUES (?, ?, 'subtask', ?, ?, ?, ?, ?, ?, ?, ?, 'pending',
                           COALESCE((SELECT workspace_id FROM tasks WHERE id = ?), 'default'), ?, ?, ?, ?)""",
                (ids[i], task["id"], st.get("title") or f"子任务 {i + 1}", st.get("description") or "",
                 st.get("capability") or "text", st.get("role") or "",
                 json.dumps(dep_ids, ensure_ascii=False), st.get("deliverable") or "", st.get("acceptance") or "",
                 i, task["id"],
                 json.dumps(st.get("eda_args") or [], ensure_ascii=False),
                 json.dumps(st.get("verify_args") or [], ensure_ascii=False),
                 now, now),
            )
        audit.log(self.db, "system", "plan_done", "task", task["id"], {"subtask_count": len(plan.get("subtasks") or [])})

    def _do_exec_planning(self, task: dict):
        subtasks = self.subtasks(task["id"])
        exec_plan = exec_planner.build_exec_plan(self.db, subtasks)
        self._set_task(task["id"], exec_plan_json=json.dumps(exec_plan, ensure_ascii=False),
                       stage=S.STAGE_G3, status=S.STATUS_AWAITING, error=None)
        audit.log(self.db, "system", "exec_plan_done", "task", task["id"],
                  {"total_est_cost": exec_plan.get("total_est_cost"), "subtasks": len(subtasks)})

    def _do_executing(self, task: dict):
        self._set_task(task["id"], status=S.STATUS_RUNNING, error=None)
        outcome = executor.execute_task(self.registry, self.db, self.config, task)
        if outcome.get("interrupted") == "cancelled":
            self._set_task(task["id"], stage=S.STAGE_CANCELLED, status=S.STATUS_CANCELLED, paused=0,
                           error=outcome.get("error") or "任务已取消")
            return
        if outcome.get("interrupted") == "paused":
            self._set_task(task["id"], status=S.STATUS_PAUSED, paused=1)
            return
        if not outcome.get("ok"):
            self._set_task(task["id"], status=S.STATUS_BLOCKED, error=outcome.get("error") or "执行失败")
            return
        self._set_task(task["id"], stage=S.STAGE_G4, status=S.STATUS_AWAITING, error=None)
        audit.log(self.db, "system", "executing_done", "task", task["id"], {})

    def _do_summarizing(self, task: dict):
        subs = self.subtasks(task["id"])
        items = [{"title": s["title"], "role": s.get("assigned_role"), "status": s["status"],
                  "result": s.get("result_text") or ""} for s in subs]
        spec = loads(task.get("spec_json"), None) or task.get("spec") or {}
        meta = {"kind": "summarize", "goal": spec.get("goal") or task.get("title"), "subtasks": items}
        req = AdapterRequest(
            capability="text",
            prompt="请汇总以下子任务结果，给出交付说明：\n" + json.dumps(items, ensure_ascii=False),
            meta=meta,
            max_tokens=1200,
        )
        res = self.registry.run("text", req, task_id=task["id"])
        summary_text = res.text if res.ok else "\n".join(f"- {it['title']}：{truncate(it['result'], 100)}" for it in items)

        # 用量统计（真实费用取 executions.cost 汇总）
        u = usage.task_usage(self.db, task["id"])
        row = {"n": u["attempts"], "tin": u["tokens_in"], "tout": u["tokens_out"]}
        cost = u["cost"]

        report = {
            "summary": summary_text,
            "goal": meta["goal"],
            "subtasks": [{"title": s["title"], "role": s.get("assigned_role"), "status": s["status"],
                          "deliverable": s.get("deliverable"), "result": s.get("result_text") or ""} for s in subs],
            "usage": {"attempts": row["n"], "tokens_in": row["tin"], "tokens_out": row["tout"],
                      "cost": cost, "est_cost": cost, "currency": u["currency"]},
            "generated_at": now_iso(),
        }
        self._set_task(task["id"], report_json=json.dumps(report, ensure_ascii=False))
        # 若本次汇总是“④ 结果验收”补充信息后触发的重做，汇总完应回到 ④ 继续验收；否则正常完成
        last = self.db.query_one("SELECT action, stage FROM approvals WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task["id"],))
        if last and last.get("action") == "supplement" and last.get("stage") == S.STAGE_G4:
            self._set_task(task["id"], stage=S.STAGE_G4, status=S.STATUS_AWAITING, error=None)
            audit.log(self.db, "system", "summary_redo", "task", task["id"], {"note": "补充信息后重新汇总，待再次验收"})
            self._notify_gate(self._require(task["id"]))
            return
        self._set_task(task["id"], stage=S.STAGE_COMPLETED, status=S.STATUS_COMPLETED, error=None)
        audit.log(self.db, "system", "completed", "task", task["id"], {"tokens_in": row["tin"], "tokens_out": row["tout"]})
        self.notifier.push(
            task["id"], KIND_COMPLETED, f"任务已完成：{truncate(task.get('title') or '', 40)}",
            "AI 已完成全部环节并生成交付报告，请打开任务查看结果并归档。", "view",
        )

    # ------------------------------------------------------------------ 子任务维护与单子任务重试
    def _refresh_report(self, task_id: str) -> None:
        """子任务重试后刷新报告里的子任务结果与用量（不重新调用汇总模型）。"""
        task = self._require(task_id)
        report = loads(task.get("report_json"), {}) or {}
        subs = self.subtasks(task_id)
        report["subtasks"] = [{"title": s["title"], "role": s.get("assigned_role"), "status": s["status"],
                               "deliverable": s.get("deliverable"), "result": s.get("result_text") or ""} for s in subs]
        u = usage.task_usage(self.db, task_id)
        report["usage"] = {"attempts": u["attempts"], "tokens_in": u["tokens_in"], "tokens_out": u["tokens_out"],
                           "cost": u["cost"], "est_cost": u["cost"], "currency": u["currency"]}
        report["generated_at"] = now_iso()
        self._set_task(task_id, report_json=json.dumps(report, ensure_ascii=False))

    def retry_subtask(self, task_id: str, subtask_id: str, operator: str = "boss") -> dict:
        """只重新执行一个子任务；成功且全部子任务完成时回到 ④ 结果验收。"""
        task = self._require(task_id)
        if task["stage"] in S.TERMINAL_STAGES:
            raise ValueError("任务已结束，无法重试子任务")
        st = self.db.query_one("SELECT * FROM tasks WHERE id = ? AND parent_id = ? AND kind = 'subtask'",
                               (subtask_id, task_id))
        if not st:
            raise LookupError("子任务不存在")
        deps = loads(st.get("depends_on_json"), []) or []
        upstream = []
        for dep_id in deps:
            dep = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (dep_id,))
            if not dep or dep.get("status") != "completed":
                raise ValueError("依赖的子任务尚未完成，无法单独重试该子任务")
            upstream.append({"title": dep.get("title"), "role": dep.get("assigned_role"), "result": dep.get("result_text") or ""})
        self.db.execute("UPDATE tasks SET status = 'running', error = NULL WHERE id = ?", (subtask_id,))
        result = executor.run_subtask_once(self.registry, self.db, self.config, task, st, upstream)
        ev_json = None
        try:
            if getattr(result, "evidence", None):
                ev_json = truncate(dumps(result.evidence), 60000)
        except Exception:
            ev_json = None
        if result.ok:
            self.db.execute("UPDATE tasks SET status = 'completed', result_text = ?, error = NULL, evidence_json = ? WHERE id = ?",
                            (result.text or "", ev_json, subtask_id))
        else:
            self.db.execute("UPDATE tasks SET status = 'blocked', error = ?, evidence_json = COALESCE(?, evidence_json) WHERE id = ?",
                            (truncate(result.error or "未知错误", 500), ev_json, subtask_id))
        audit.log(self.db, operator, "retry_subtask", "task", task_id,
                  {"subtask_id": subtask_id, "ok": bool(result.ok)})
        if result.ok:
            subs = self.subtasks(task_id)
            if all(s.get("status") == "completed" for s in subs):
                self._set_task(task_id, stage=S.STAGE_G4, status=S.STATUS_AWAITING, error=None)
                if loads(task.get("report_json"), None):
                    self._refresh_report(task_id)
                self._notify_gate(self._require(task_id))
            elif loads(task.get("report_json"), None):
                self._refresh_report(task_id)
        else:
            self._set_task(task_id, status=S.STATUS_BLOCKED, error=f"子任务「{st['title']}」重试失败：{truncate(result.error or '', 300)}")
        return self.task_detail(task_id)

    def _require_g2_editable(self, task_id: str) -> dict:
        task = self._require(task_id)
        if task["stage"] != S.STAGE_G2 or task["status"] != S.STATUS_AWAITING:
            raise ValueError("只有处于「方案审批」等待状态的任务可以增删改子任务")
        return task

    def _validate_depends(self, task_id: str, depends_on, self_id: str | None = None) -> list[str]:
        if depends_on is None:
            return []
        if not isinstance(depends_on, list):
            raise ValueError("depends_on 必须是子任务 id 数组")
        existing = {r["id"] for r in self.subtasks(task_id)}
        out: list[str] = []
        for dep in depends_on:
            dep = str(dep)
            if dep == self_id:
                raise ValueError("子任务不能依赖自身")
            if dep not in existing:
                raise ValueError(f"依赖的子任务不存在：{dep}")
            if dep not in out:
                out.append(dep)
        return out

    def _sync_plan_json(self, task_id: str) -> None:
        task = self._require(task_id)
        plan = loads(task.get("plan_json"), {}) or {}
        subs = self.subtasks(task_id)
        id_to_idx = {s["id"]: i for i, s in enumerate(subs)}
        plan["subtasks"] = [{
            "title": s["title"],
            "description": s.get("description") or "",
            "capability": s.get("capability") or "text",
            "role": s.get("assigned_role") or "",
            "depends_on": [id_to_idx[d] for d in (s.get("depends_on") or []) if d in id_to_idx],
            "deliverable": s.get("deliverable") or "",
            "acceptance": s.get("acceptance") or "",
            "eda_args": s.get("eda_args") or [],
            "verify_args": s.get("verify_args") or [],
        } for s in subs]
        self._set_task(task_id, plan_json=json.dumps(plan, ensure_ascii=False))

    def add_subtask(self, task_id: str, data: dict, operator: str = "boss") -> dict:
        self._require_g2_editable(task_id)
        title = (data.get("title") or "").strip()
        if not title:
            raise ValueError("子任务标题不能为空")
        capability = (data.get("capability") or "text").strip() or "text"
        deps = self._validate_depends(task_id, data.get("depends_on") or [])
        count = len(self.subtasks(task_id))
        sid = new_id("sub")
        now = now_iso()
        self.db.execute(
            """INSERT INTO tasks (id, parent_id, kind, title, description, capability, assigned_role,
               depends_on_json, deliverable, acceptance, sort_order, status, workspace_id,
               eda_args_json, verify_args_json, created_at, updated_at)
               VALUES (?, ?, 'subtask', ?, ?, ?, ?, ?, ?, ?, ?, 'pending',
                       COALESCE((SELECT workspace_id FROM tasks WHERE id = ?), 'default'), ?, ?, ?, ?)""",
            (sid, task_id, title, data.get("description") or "", capability, data.get("assigned_role") or "",
             json.dumps(deps, ensure_ascii=False), data.get("deliverable") or "", data.get("acceptance") or "",
             count, task_id,
             json.dumps(_args_list(data.get("eda_args")), ensure_ascii=False),
             json.dumps(_args_list(data.get("verify_args")), ensure_ascii=False),
             now, now),
        )
        self._sync_plan_json(task_id)
        audit.log(self.db, operator, "add_subtask", "task", task_id, {"subtask_id": sid, "title": title})
        return self.task_detail(task_id)

    def update_subtask(self, task_id: str, subtask_id: str, data: dict, operator: str = "boss") -> dict:
        self._require_g2_editable(task_id)
        st = self.db.query_one("SELECT * FROM tasks WHERE id = ? AND parent_id = ? AND kind = 'subtask'",
                               (subtask_id, task_id))
        if not st:
            raise LookupError("子任务不存在")
        fields: dict = {}
        if "title" in data:
            title = (data.get("title") or "").strip()
            if not title:
                raise ValueError("子任务标题不能为空")
            fields["title"] = title
        for key in ("description", "assigned_role", "deliverable", "acceptance"):
            if key in data:
                fields[key] = data.get(key) or ""
        if "capability" in data:
            fields["capability"] = (data.get("capability") or "text").strip() or "text"
        if "eda_args" in data:
            fields["eda_args_json"] = json.dumps(_args_list(data.get("eda_args")), ensure_ascii=False)
        if "verify_args" in data:
            fields["verify_args_json"] = json.dumps(_args_list(data.get("verify_args")), ensure_ascii=False)
        if "depends_on" in data:
            deps = self._validate_depends(task_id, data.get("depends_on") or [], self_id=subtask_id)
            fields["depends_on_json"] = json.dumps(deps, ensure_ascii=False)
        if fields:
            fields["updated_at"] = now_iso()
            cols = ", ".join(f"{k} = ?" for k in fields)
            self.db.execute(f"UPDATE tasks SET {cols} WHERE id = ?", (*fields.values(), subtask_id))
            self._sync_plan_json(task_id)
            audit.log(self.db, operator, "update_subtask", "task", task_id,
                      {"subtask_id": subtask_id, "fields": sorted(k for k in fields if k != "updated_at")})
        return self.task_detail(task_id)

    def delete_subtask(self, task_id: str, subtask_id: str, operator: str = "boss") -> dict:
        self._require_g2_editable(task_id)
        st = self.db.query_one("SELECT * FROM tasks WHERE id = ? AND parent_id = ? AND kind = 'subtask'",
                               (subtask_id, task_id))
        if not st:
            raise LookupError("子任务不存在")
        self.db.execute("DELETE FROM tasks WHERE id = ?", (subtask_id,))
        # 其它子任务去掉对它的依赖，并重排 sort_order
        remaining = self.subtasks(task_id)
        for i, s in enumerate(remaining):
            deps = [d for d in (s.get("depends_on") or []) if d != subtask_id]
            self.db.execute("UPDATE tasks SET depends_on_json = ?, sort_order = ? WHERE id = ?",
                            (json.dumps(deps, ensure_ascii=False), i, s["id"]))
        self._sync_plan_json(task_id)
        audit.log(self.db, operator, "delete_subtask", "task", task_id, {"subtask_id": subtask_id})
        return self.task_detail(task_id)

    # ------------------------------------------------------------------ 报告与超时提醒
    def report_markdown(self, task_id: str) -> str:
        task = self._require(task_id)
        report = loads(task.get("report_json"), {}) or {}
        if not report:
            raise ValueError("该任务尚未生成交付报告")
        lines = [
            f"# {task['title']}", "",
            f"- 任务编号：{task['id']}",
            f"- 生成时间：{report.get('generated_at') or ''}", "",
        ]
        if report.get("goal"):
            lines += ["## 目标", "", str(report["goal"]), ""]
        if report.get("summary"):
            lines += ["## 交付说明", "", str(report["summary"]), ""]
        lines += ["## 子任务结果", ""]
        for i, st in enumerate(report.get("subtasks") or [], 1):
            lines += [
                f"### {i}. {st.get('title') or ''}", "",
                f"- 角色：{st.get('role') or ''}",
                f"- 状态：{st.get('status') or ''}",
                f"- 交付产物：{st.get('deliverable') or ''}", "",
                str(st.get("result") or "（无结果）"), "",
            ]
        u = report.get("usage") or {}
        cost = u.get("cost", u.get("est_cost", 0))
        lines += [
            "## 用量与费用", "",
            f"- 调用次数：{u.get('attempts', 0)}",
            f"- 输入 tokens：{u.get('tokens_in', 0)}",
            f"- 输出 tokens：{u.get('tokens_out', 0)}",
            f"- 费用：{cost} {u.get('currency', '元')}", "",
        ]
        return "\n".join(lines)

    def export_delivery(self, task_id: str, operator: str = "boss") -> tuple[str, bytes]:
        """导出交付包 zip（仅「已完成」任务）；同时在数据目录 artifacts/<task_id>/ 留存一份。"""
        from . import delivery
        filename, data, manifest = delivery.build_bundle(self, task_id)
        try:
            out_dir = self.config.artifacts_dir / task_id
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / filename).write_bytes(data)
        except Exception:
            pass  # 留存失败不影响下载
        audit.log(self.db, operator, "export_delivery", "task", task_id,
                  {"filename": filename, "bytes": len(data), "files": len(manifest.get("files") or [])})
        return filename, data

    def check_timeouts(self) -> int:
        """扫描待审批任务：超过该关超时分钟数且动作为 remind 时推送超时提醒。"""
        tmpl = self.approval_template()
        now = datetime.fromisoformat(now_iso())
        rows = self.db.query(
            "SELECT * FROM tasks WHERE kind = 'requirement' AND status = ?", (S.STATUS_AWAITING,)
        )
        pushed = 0
        for task in rows:
            stage = task.get("stage")
            task_tmpl = loads(task.get("approval_template_json"), None) or tmpl
            gates = task_tmpl.get("gates") or {}
            cfg = gates.get(stage) or {}
            minutes = int(cfg.get("timeout_minutes") or 0)
            if minutes <= 0 or str(cfg.get("timeout_action") or "wait") != "remind":
                continue
            started_raw = task.get("updated_at") or task.get("created_at")
            try:
                started = datetime.fromisoformat(started_raw)
            except (TypeError, ValueError):
                continue
            if started.tzinfo is None:
                started = started.replace(tzinfo=now.tzinfo)
            if now - started < timedelta(minutes=minutes):
                continue
            existing = self.db.query_one(
                "SELECT id FROM notifications WHERE task_id = ? AND kind = ? AND ts >= ? ORDER BY id DESC LIMIT 1",
                (task["id"], KIND_TIMEOUT, started_raw),
            )
            if existing:
                continue
            gate = S.gate_for_stage(stage)
            gate_text = f"{gate.index}：{gate.name}" if gate else stage
            self.notifier.push(
                task["id"], KIND_TIMEOUT, f"审批超时提醒：{gate_text} · {truncate(task.get('title') or '', 40)}",
                f"任务已在「{S.STAGE_LABELS.get(stage, stage)}」等待超过 {minutes} 分钟，请尽快处理。", "approve",
            )
            pushed += 1
        return pushed

    # ------------------------------------------------------------------ 主动通知
    def _task_title(self, task_id: str) -> str:
        row = self.db.query_one("SELECT title FROM tasks WHERE id = ?", (task_id,)) or {}
        return row.get("title") or ""

    def _notify_blocked(self, task_id: str, error: str, stage: str | None = None) -> None:
        """任务最终受阻（无法自动恢复）时推送「出现问题」通知。"""
        title = self._task_title(task_id)
        prefix = f"环节「{S.STAGE_LABELS.get(stage, stage)}」出错：" if stage else ""
        self.notifier.push(
            task_id, KIND_ERROR, f"任务出现问题：{truncate(title or '', 40)}",
            f"{prefix}{error}\n\n请打开任务查看详情：可补充信息或驳回重试；若为模型 / 密钥问题，请到「设置」检查提供方与密钥。",
            "fix",
        )

    def _notify_gate(self, task: dict) -> None:
        """到达审批关：把 AI 的请求 / 问题主动推送给用户。"""
        gate = S.gate_for_stage(task.get("stage"))
        if not gate:
            return
        title = truncate(task.get("title") or "", 40)
        lines: list[str] = []
        if gate.code == "g1":
            spec = loads(task.get("spec_json"), {}) or {}
            if spec.get("restatement"):
                lines.append("AI 对需求的理解：\n" + str(spec["restatement"]))
            elif spec.get("goal"):
                lines.append("AI 理解的目标：" + str(spec["goal"]))
            questions = [str(q).strip() for q in (spec.get("open_questions") or []) if str(q).strip()]
            if questions:
                lines.append("需要你确认的问题：\n" + "\n".join(f"· {q}" for q in questions))
            lines.append("请打开任务审批：确认理解无误（通过），或补充信息 / 驳回。")
        elif gate.code == "g2":
            plan = loads(task.get("plan_json"), {}) or {}
            if plan.get("summary"):
                lines.append("方案说明：" + str(plan["summary"]))
            lines.append(f"共拆解 {len(plan.get('subtasks') or [])} 个子任务，请审批方案（可补充信息 / 驳回重做）。")
        elif gate.code == "g3":
            ep = loads(task.get("exec_plan_json"), {}) or {}
            lines.append(
                f"执行计划已生成：{len(ep.get('subtasks') or [])} 个子任务，"
                f"预估成本约 {ep.get('total_est_cost', 0)} 元。"
            )
            lines.append("请确认是否开始执行（通过 / 驳回 / 补充信息）。")
        else:  # g4
            lines.append("全部子任务已执行完成，请对照验收标准检查结果并决定是否通过。")
        self.notifier.push(
            task.get("id"), KIND_APPROVAL, f"请审批 {gate.index}：{gate.name} · {title}",
            "\n".join(lines), "approve",
        )

    # ------------------------------------------------------------------ 内部工具
    def _require(self, task_id: str) -> dict:
        task = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if not task:
            raise LookupError(f"任务不存在：{task_id}")
        return task

    def _set_task(self, task_id: str, **fields) -> None:
        if not fields:
            return
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.db.execute(f"UPDATE tasks SET {cols} WHERE id = ?", (*fields.values(), task_id))

    def _append_feedback(self, task_id: str, text: str) -> None:
        task = self._require(task_id)
        merged = ((task.get("feedback") or "") + "\n" + text).strip()
        self._set_task(task_id, feedback=merged[:4000])

    def _record_approval(self, task_id: str, stage: str, action: str, target: str | None, opinion: str, operator: str) -> None:
        gate = S.gate_code(stage) or stage
        self.db.execute(
            """INSERT INTO approvals (task_id, gate, stage, action, target, opinion, operator, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (task_id, gate, stage, action, target, opinion or "", operator, None, now_iso()),
        )
        audit.log(self.db, operator, f"approval:{action}", "task", task_id,
                  {"gate": gate, "stage": stage, "target": target, "opinion": truncate(opinion or "", 200)})

    # ------------------------------------------------------------------ 团队与配置
    def _decorate_team(self, team: dict) -> dict:
        """补齐团队的角色与模板元信息（模板来源/版本/指纹/是否已自定义）。"""
        team["roles"] = self.db.query("SELECT * FROM team_roles WHERE team_id = ? ORDER BY sort_order, id", (team["id"],))
        for r in team["roles"]:
            r["input_artifacts"] = loads(r.pop("input_artifacts_json", None), []) or []
            r["output_artifacts"] = loads(r.pop("output_artifacts_json", None), []) or []
            r["tools"] = loads(r.pop("tools_json", None), []) or []
        meta = loads(team.pop("template_meta_json", None), {}) or {}
        team["template"] = {
            "source": team.pop("template_source", None) or "",
            "version": team.pop("template_version", None) or "",
            "hash": team.pop("template_hash", None) or "",
            "baseline_hash": meta.get("baseline_hash") or "",
            "modified": False,
            "meta": meta,
        }
        if team["template"]["source"] or team["template"]["version"]:
            from .seed import eda_template_hash
            current = eda_template_hash(team["roles"])
            baseline = team["template"]["baseline_hash"] or team["template"]["hash"]
            team["template"]["modified"] = bool(current and baseline and current != baseline)
        return team

    def list_teams(self) -> list[dict]:
        teams = self.db.query("SELECT * FROM teams ORDER BY id")
        return [self._decorate_team(t) for t in teams]

    def eda_template_status(self) -> dict:
        """内置 EDA 团队模板版本状态：模板基线 vs 当前 easyeda-agent CLI 版本、是否被自定义修改。"""
        from . import seed as seed_mod
        team = self.db.query_one("SELECT * FROM teams WHERE name = ? AND is_builtin = 1", (seed_mod.EDA_TEAM["name"],))
        if not team:
            return {"available": False, "reason": "未找到内置 EDA 设计团队"}
        decorated = self._decorate_team(dict(team))
        tpl = decorated["template"]
        cli_version = ""
        try:
            snap = self.eda_env.snapshot() if self.eda_env is not None else None
            if isinstance(snap, dict):
                cli_version = str((snap.get("cli") or {}).get("version") or "")
        except Exception:
            cli_version = ""
        version_match = None
        if cli_version and tpl["version"]:
            version_match = cli_version == tpl["version"]
        return {
            "available": True,
            "team_id": team["id"],
            "name": team["name"],
            "source": tpl["source"] or seed_mod.EDA_TEMPLATE_SOURCE,
            "template_version": tpl["version"] or seed_mod.EDA_TEMPLATE_VERSION,
            "latest_version": seed_mod.EDA_TEMPLATE_VERSION,
            "upgradable": (tpl["version"] or seed_mod.EDA_TEMPLATE_VERSION) != seed_mod.EDA_TEMPLATE_VERSION,
            "cli_version": cli_version,
            "version_match": version_match,
            "modified": bool(tpl["modified"]),
            "roles": len(decorated["roles"]),
        }

    def create_team(self, name: str, description: str = "", roles: list[dict] | None = None) -> int:
        if not (name or "").strip():
            raise ValueError("团队名称不能为空")
        if self.db.query_one("SELECT id FROM teams WHERE name = ?", (name.strip(),)):
            raise ValueError("同名团队已存在")
        team_id = self.db.execute("INSERT INTO teams (name, description, is_builtin, created_at) VALUES (?, ?, 0, ?)",
                                  (name.strip(), description or "", now_iso()))
        for i, role in enumerate(roles or []):
            self._insert_role(team_id, role, i)
        audit.log(self.db, "boss", "create_team", "team", str(team_id), {"name": name})
        self.sync_team_folder(team_id)
        return team_id

    # ------------------------------------------------------------------ 团队模板文件夹（投影）
    def sync_team_folder(self, team_id: int) -> str | None:
        team = self.get_team(team_id)
        if not team:
            return None
        try:
            return team_files.export_team(self.config, team)
        except Exception as exc:
            audit.log(self.db, "system", "team_export_error", "team", str(team_id), {"error": f"{type(exc).__name__}：{exc}"})
            return None

    def sync_all_team_folders(self) -> list[str]:
        out = []
        for team in self.list_teams():
            try:
                out.append(team_files.export_team(self.config, self.get_team(team["id"]) or team))
            except Exception as exc:
                audit.log(self.db, "system", "team_export_error", "team", str(team.get("id")), {"error": f"{type(exc).__name__}：{exc}"})
        return out

    def add_team_role(self, team_id: int, role: dict) -> int:
        count = len(self.db.query("SELECT id FROM team_roles WHERE team_id = ?", (team_id,)))
        rid = self._insert_role(team_id, role, count)
        audit.log(self.db, "boss", "add_role", "team", str(team_id), {"role": role.get("name")})
        self.sync_team_folder(team_id)
        return rid

    def _insert_role(self, team_id: int, role: dict, order: int) -> int:
        return self.db.execute(
            """INSERT INTO team_roles (team_id, role_key, name, duty, capability, prompt, tools_json,
               input_artifacts_json, output_artifacts_json, sort_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (team_id, role.get("role_key") or f"role_{order}", role.get("name") or f"角色 {order + 1}",
             role.get("duty") or "", role.get("capability") or "text", role.get("prompt") or "",
             json.dumps(role.get("tools") or [], ensure_ascii=False),
             json.dumps(role.get("input_artifacts") or [], ensure_ascii=False),
             json.dumps(role.get("output_artifacts") or [], ensure_ascii=False), order),
        )

    def _require_team(self, team_id: int) -> dict:
        team = self.db.query_one("SELECT * FROM teams WHERE id = ?", (team_id,))
        if not team:
            raise ValueError("团队不存在")
        return team

    def get_team(self, team_id: int) -> dict | None:
        team = self.db.query_one("SELECT * FROM teams WHERE id = ?", (team_id,))
        if not team:
            return None
        return self._decorate_team(team)

    def update_team(self, team_id: int, data: dict) -> dict:
        team = self._require_team(team_id)
        name = (data.get("name") if data.get("name") is not None else team["name"] or "").strip()
        if not name:
            raise ValueError("团队名称不能为空")
        if self.db.query_one("SELECT id FROM teams WHERE name = ? AND id != ?", (name, team_id)):
            raise ValueError("同名团队已存在")
        description = data.get("description") if data.get("description") is not None else team["description"]
        self.db.execute("UPDATE teams SET name = ?, description = ? WHERE id = ?", (name, description or "", team_id))
        audit.log(self.db, "boss", "update_team", "team", str(team_id), {"name": name})
        self.sync_team_folder(team_id)
        return self.get_team(team_id)

    def delete_team(self, team_id: int) -> None:
        team = self._require_team(team_id)
        if team.get("is_builtin"):
            raise ValueError("内置团队不可删除，可复制为自定义团队后再修改")
        self.db.execute("DELETE FROM teams WHERE id = ?", (team_id,))
        # 任务模板里引用的团队一并清空
        templates = self.list_task_templates()
        changed = False
        for t in templates:
            if t.get("team_id") == team_id:
                t["team_id"] = None
                changed = True
        if changed:
            self.db.setting_set("task_templates", templates)
        audit.log(self.db, "boss", "delete_team", "team", str(team_id), {"name": team["name"]})
        team_files.remove_team_folder(self.config, team)

    def copy_team(self, team_id: int, new_name: str | None = None) -> int:
        team = self._require_team(team_id)
        base = (new_name or "").strip() or f"{team['name']}（副本）"
        name = base
        i = 2
        while self.db.query_one("SELECT id FROM teams WHERE name = ?", (name,)):
            name = f"{base}{i}"
            i += 1
        roles = [
            {k: r.get(k) for k in ("role_key", "name", "duty", "capability", "prompt", "tools", "input_artifacts", "output_artifacts")}
            for r in (self.get_team(team_id) or {}).get("roles", [])
        ]
        return self.create_team(name, team.get("description") or "", roles)

    def update_team_role(self, team_id: int, role_id: int, data: dict) -> dict:
        role = self.db.query_one("SELECT * FROM team_roles WHERE id = ? AND team_id = ?", (role_id, team_id))
        if not role:
            raise ValueError("角色不存在")
        fields: dict = {}
        for key in ("name", "duty", "capability", "prompt"):
            if key in data and data[key] is not None:
                fields[key] = str(data[key]).strip() if key in ("name", "capability") else str(data[key])
        if "name" in fields and not fields["name"]:
            raise ValueError("角色名称不能为空")
        if data.get("role_key"):
            rk = str(data["role_key"]).strip()
            if self.db.query_one("SELECT id FROM team_roles WHERE team_id = ? AND role_key = ? AND id != ?", (team_id, rk, role_id)):
                raise ValueError("角色标识已存在")
            fields["role_key"] = rk
        for key, col in (("tools", "tools_json"), ("input_artifacts", "input_artifacts_json"), ("output_artifacts", "output_artifacts_json")):
            if key in data and data[key] is not None:
                val = data[key]
                if isinstance(val, str):
                    sep = "," if key == "tools" else "\n"
                    val = [s.strip() for s in val.replace("，", sep).replace("、", sep).split(sep) if s.strip()]
                if not isinstance(val, list):
                    raise ValueError(f"{key} 必须是列表")
                fields[col] = json.dumps(val, ensure_ascii=False)
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            self.db.execute(f"UPDATE team_roles SET {sets} WHERE id = ? AND team_id = ?", [*fields.values(), role_id, team_id])
        audit.log(self.db, "boss", "update_role", "team", str(team_id), {"role_id": role_id, "name": fields.get("name") or role["name"]})
        self.sync_team_folder(team_id)
        return self.db.query_one("SELECT * FROM team_roles WHERE id = ?", (role_id,))

    def delete_team_role(self, team_id: int, role_id: int) -> None:
        role = self.db.query_one("SELECT id, name FROM team_roles WHERE id = ? AND team_id = ?", (role_id, team_id))
        if not role:
            raise ValueError("角色不存在")
        self.db.execute("DELETE FROM team_roles WHERE id = ?", (role_id,))
        audit.log(self.db, "boss", "delete_role", "team", str(team_id), {"role_id": role_id, "name": role["name"]})
        self.sync_team_folder(team_id)

    # ------------------------------------------------------------------ 任务模板库
    def list_task_templates(self) -> list[dict]:
        items = self.db.setting_get("task_templates", []) or []
        return [t for t in items if isinstance(t, dict)]

    def save_task_template(self, data: dict) -> dict:
        name = (data.get("name") or "").strip()
        if not name:
            raise ValueError("模板名称不能为空")
        description = data.get("description") or ""
        team_id = data.get("team_id")
        team_id = int(team_id) if team_id not in (None, "", 0) else None
        if team_id is not None and not self.db.query_one("SELECT id FROM teams WHERE id = ?", (team_id,)):
            raise ValueError("默认团队不存在")
        approval = data.get("approval_template")
        if approval is not None and not isinstance(approval, dict):
            raise ValueError("审批模板必须是对象")
        items = self.list_task_templates()
        tid = data.get("id")
        now = now_iso()
        if tid:
            cur = next((t for t in items if t.get("id") == tid), None)
            if not cur:
                raise ValueError("模板不存在")
            cur.update({"name": name, "description": description, "team_id": team_id,
                        "approval_template": approval, "updated_at": now})
            saved = cur
        else:
            saved = {"id": new_id("tpl"), "name": name, "description": description, "team_id": team_id,
                     "approval_template": approval, "created_at": now, "updated_at": now}
            items.append(saved)
        self.db.setting_set("task_templates", items)
        audit.log(self.db, "boss", "save_task_template", "template", str(saved["id"]), {"name": name})
        return saved

    def delete_task_template(self, template_id: str) -> None:
        items = self.list_task_templates()
        keep = [t for t in items if t.get("id") != template_id]
        if len(keep) == len(items):
            raise ValueError("模板不存在")
        self.db.setting_set("task_templates", keep)
        audit.log(self.db, "boss", "delete_task_template", "template", str(template_id), {})

    # ------------------------------------------------------------------ 案例库（Phase 3.2）
    def case_library(self) -> dict:
        from . import cases as case_lib
        return case_lib.catalog_info(self.db)

    def search_cases(self, query: str, limit: int = 5) -> list[dict]:
        from . import cases as case_lib
        return case_lib.search_cases(self.db, query, limit=limit)

    # ------------------------------------------------------------------ 轻量知识库（任务参考资料）
    def add_knowledge(self, task_id: str, path: str, name: str | None = None) -> dict:
        from .knowledge import add_knowledge as _add
        self._require(task_id)
        item = _add(self.db, task_id, path, name)
        audit.log(self.db, "boss", "add_knowledge", "task", task_id,
                  {"item_id": item["id"], "name": item["name"], "error": item.get("error")})
        return {k: v for k, v in item.items() if k != "content"}

    def list_knowledge(self, task_id: str) -> list[dict]:
        from .knowledge import list_knowledge as _list
        self._require(task_id)
        return _list(self.db, task_id)

    def delete_knowledge(self, task_id: str, item_id: str) -> None:
        from .knowledge import delete_knowledge as _del
        self._require(task_id)
        if not _del(self.db, task_id, item_id):
            raise LookupError("参考资料不存在")
        audit.log(self.db, "boss", "delete_knowledge", "task", task_id, {"item_id": item_id})

    # ------------------------------------------------------------------ 提供方与密钥
    def list_providers(self) -> list[dict]:
        rows = self.db.query("SELECT * FROM providers ORDER BY capability, sort_order, id")
        for r in rows:
            r["config"] = loads(r.pop("config_json", None), {}) or {}
            r["key_count"] = (self.db.query_one("SELECT COUNT(*) AS n FROM api_keys WHERE provider_id = ?", (r["id"],)) or {"n": 0})["n"]
        return rows

    def add_provider(self, name: str, capability: str, adapter: str, base_url: str | None = None,
                     model: str | None = None, config: dict | None = None, needs_key: bool | None = None,
                     sort_order: int = 50) -> int:
        if not (name or "").strip():
            raise ValueError("提供方名称不能为空")
        if adapter not in ("builtin", "llm", "eda"):
            raise ValueError("适配器只能是 builtin / llm / eda")
        if needs_key is None:
            needs_key = adapter == "llm"
        pid = self.db.execute(
            """INSERT INTO providers (name, capability, adapter, base_url, model, config_json, needs_key, enabled, sort_order, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
            (name.strip(), capability or "text", adapter, base_url, model,
             json.dumps(config or {}, ensure_ascii=False), 1 if needs_key else 0, int(sort_order), now_iso()),
        )
        audit.log(self.db, "boss", "add_provider", "provider", str(pid), {"name": name, "capability": capability})
        return pid

    def toggle_provider(self, provider_id: int, enabled: bool) -> None:
        self.db.execute("UPDATE providers SET enabled = ? WHERE id = ?", (1 if enabled else 0, provider_id))

    def update_provider(self, provider_id: int, data: dict, operator: str = "boss") -> dict:
        """修改提供方的名称、接口地址、模型、配置（协议/单价/流式等）或启用状态。"""
        row = self.db.query_one("SELECT * FROM providers WHERE id = ?", (provider_id,))
        if not row:
            raise LookupError("提供方不存在")
        fields: dict = {}
        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                raise ValueError("提供方名称不能为空")
            fields["name"] = name
        if "base_url" in data:
            fields["base_url"] = data.get("base_url") or None
        if "model" in data:
            fields["model"] = data.get("model") or None
        if "capability" in data:
            fields["capability"] = (data.get("capability") or "text").strip() or "text"
        if "enabled" in data:
            fields["enabled"] = 1 if data.get("enabled") else 0
        if "config" in data:
            cfg = data.get("config")
            if not isinstance(cfg, dict):
                raise ValueError("config 必须是对象")
            fields["config_json"] = json.dumps(cfg, ensure_ascii=False)
        if fields:
            cols = ", ".join(f"{k} = ?" for k in fields)
            self.db.execute(f"UPDATE providers SET {cols} WHERE id = ?", (*fields.values(), provider_id))
            audit.log(self.db, operator, "update_provider", "provider", str(provider_id),
                      {"fields": sorted(k for k in fields if k != "config_json")})
        out = self.db.query_one("SELECT * FROM providers WHERE id = ?", (provider_id,))
        out["config"] = loads(out.pop("config_json", None), {}) or {}
        return out

    def delete_provider(self, provider_id: int) -> None:
        self.db.execute("DELETE FROM providers WHERE id = ?", (provider_id,))
        audit.log(self.db, "boss", "delete_provider", "provider", str(provider_id), {})

    def add_key(self, provider_id: int, label: str, secret: str, weight: int = 1) -> dict:
        if not (secret or "").strip():
            raise ValueError("密钥不能为空")
        provider = self.db.query_one("SELECT id FROM providers WHERE id = ?", (provider_id,))
        if not provider:
            raise ValueError("提供方不存在")
        ciphertext = self.vault.encrypt(secret.strip())
        hint = mask_secret(secret.strip())
        kid = self.db.execute(
            """INSERT INTO api_keys (provider_id, label, ciphertext, hint, weight, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'active', ?)""",
            (provider_id, (label or "默认").strip(), ciphertext, hint, max(1, int(weight or 1)), now_iso()),
        )
        audit.log(self.db, "boss", "add_key", "provider", str(provider_id), {"label": label, "hint": hint})
        return {"id": kid, "label": label, "hint": hint}

    def list_keys(self) -> list[dict]:
        rows = self.db.query(
            "SELECT k.id, k.provider_id, p.name AS provider_name, k.label, k.hint, k.weight, k.status, k.fail_count, k.cooldown_until, k.total_requests, k.total_tokens, k.last_used_at FROM api_keys k JOIN providers p ON p.id = k.provider_id ORDER BY k.id"
        )
        return rows

    def delete_key(self, key_id: int) -> None:
        self.db.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
        audit.log(self.db, "boss", "delete_key", "key", str(key_id), {})

    def re_enable_key(self, key_id: int) -> None:
        self.db.execute("UPDATE api_keys SET status = 'active', fail_count = 0, cooldown_until = NULL WHERE id = ?", (key_id,))
        audit.log(self.db, "boss", "resume_key", "key", str(key_id), {})

    def rotate_key(self, key_id: int, secret: str) -> dict:
        """轮换某个 API 密钥的内容：重新加密、更新尾号并恢复为可用状态。"""
        secret = (secret or "").strip()
        if not secret:
            raise ValueError("新密钥不能为空")
        row = self.db.query_one("SELECT id, provider_id FROM api_keys WHERE id = ?", (key_id,))
        if not row:
            raise ValueError("密钥不存在")
        ciphertext = self.vault.encrypt(secret)
        hint = mask_secret(secret)
        self.db.execute(
            "UPDATE api_keys SET ciphertext = ?, hint = ?, status = 'active', fail_count = 0, cooldown_until = NULL WHERE id = ?",
            (ciphertext, hint, key_id),
        )
        audit.log(self.db, "boss", "rotate_key", "key", str(key_id), {"hint": hint})
        return {"id": key_id, "provider_id": row["provider_id"], "hint": hint}

    def rotate_master_key(self) -> dict:
        """轮换主密钥：重新加密全部已存 API 密钥（密文整体替换，事务内完成）。"""
        rows = self.db.query("SELECT id, ciphertext FROM api_keys ORDER BY id")
        tokens = self.vault.rotate_master_key([r["ciphertext"] for r in rows])
        with self.db.tx() as conn:
            for row, token in zip(rows, tokens):
                conn.execute("UPDATE api_keys SET ciphertext = ? WHERE id = ?", (token, row["id"]))
        audit.log(self.db, "boss", "rotate_master_key", "security", "master_key", {"keys": len(rows)})
        return {"rotated": len(rows)}

    # ------------------------------------------------------------------ 统计
    def stats(self) -> dict:
        tasks = self.db.query_one("SELECT COUNT(*) AS n FROM tasks WHERE kind = 'requirement'") or {"n": 0}
        done = self.db.query_one("SELECT COUNT(*) AS n FROM tasks WHERE kind = 'requirement' AND stage = 'completed'") or {"n": 0}
        waiting = self.db.query_one("SELECT COUNT(*) AS n FROM tasks WHERE kind = 'requirement' AND status = 'awaiting_approval'") or {"n": 0}
        ex = self.db.query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout FROM executions"
        ) or {"n": 0, "tin": 0, "tout": 0}
        fail = self.db.query_one("SELECT COUNT(*) AS n FROM executions WHERE status = 'failed'") or {"n": 0}
        return {
            "tasks_total": tasks["n"],
            "tasks_completed": done["n"],
            "tasks_waiting": waiting["n"],
            "executions_total": ex["n"],
            "executions_failed": fail["n"],
            "tokens_in": ex["tin"],
            "tokens_out": ex["tout"],
        }

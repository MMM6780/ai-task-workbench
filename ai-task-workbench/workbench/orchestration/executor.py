"""调度执行器：按依赖关系执行子任务（无依赖可并发），失败按指数退避重试，结果写回 tasks。

- 依赖：depends_on 里的子任务必须 completed 才会调度。
- 并发：无依赖关系的子任务按执行策略的并发度并行（默认 2，可在设置里调整；1 表示完全串行）。
- 重试：最多 max_attempts 次；配置类错误（没给 EDA 动作参数、缺 Key、协议不支持）不重试。
- 循环保护：单个子任务重试有上限，单个任务总调用次数有上限，超限即阻断并提示。
- 上游输入：把依赖子任务的结果作为「上游交接产物」传给下游（只传结构化产物，不传聊天记录）。
- 任一子任务最终失败 → 根任务 blocked，已成功的保留结果，不继续调度后续。
- 断点续跑：已成功且有结果的子任务直接复用，只重跑未完成 / 失败的。
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ..adapters.base import AdapterRequest
from ..domain import stages as S
from ..services.execution_policy import execution_policy
from ..util import dumps, loads, truncate

_EDA_PROJECT_RE = re.compile(r"projects[\\/]+([^\\/\s，,。；;\"']+)", re.I)
_EPRJ_RE = re.compile(r"([A-Za-z]:[\\/][^\s，,。；;\"']*?\.eprj3?)", re.I)


def _target_project(task: dict) -> str:
    """从任务描述里解析目标 EasyEDA 工程名（projects\\<名字> 或 *.eprj3 路径）。"""
    desc = str(task.get("description") or "")
    m = _EDA_PROJECT_RE.search(desc)
    if m:
        name = m.group(1).strip()
    else:
        m = _EPRJ_RE.search(desc)
        if not m:
            return ""
        name = m.group(1).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    low = name.lower()
    for ext in (".eprj3", ".eprj"):
        if low.endswith(ext):
            return name[: -len(ext)]
    return name

_NON_RETRYABLE = ("动作参数为空", "回读校验", "未检测到", "EDA 环境未就绪", "不是任务目标工程", "缺少接口地址", "暂只支持", "暂不支持", "无可用密钥",
                  "密钥解密失败", "没有可用于", "任务已取消", "任务已暂停")
_NON_RETRYABLE_HTTP = ("HTTP 400", "HTTP 401", "HTTP 403", "HTTP 404")
_CALL_LIMIT_PREFIX = "已超过单任务总调用上限"


def _non_retryable(error: str) -> bool:
    text = error or ""
    return any(k in text for k in _NON_RETRYABLE) or any(text.startswith(k) for k in _NON_RETRYABLE_HTTP)


def _task_interrupted(db, task_id: str) -> str:
    """检查任务是否被取消或暂停：返回 'cancelled' / 'paused' / ''。"""
    row = db.query_one("SELECT stage, paused FROM tasks WHERE id = ?", (task_id,))
    if not row:
        return "cancelled"
    if row.get("stage") == S.STAGE_CANCELLED:
        return "cancelled"
    if row.get("paused"):
        return "paused"
    return ""


def _interruptible_sleep(seconds: float, db, task_id: str, stop_event: threading.Event | None = None) -> None:
    remaining = float(seconds or 0)
    while remaining > 0:
        if _task_interrupted(db, task_id) or (stop_event is not None and stop_event.is_set()):
            return
        step = min(remaining, 0.2)
        time.sleep(step)
        remaining -= step


def _calls_used(db, task_id: str) -> int:
    row = db.query_one("SELECT COUNT(*) AS n FROM executions WHERE task_id = ?", (task_id,)) or {"n": 0}
    return int(row["n"])


def _build_request(capability: str, meta: dict, prompt: str, cancel_check) -> AdapterRequest:
    return AdapterRequest(capability=capability, prompt=prompt, meta=meta, max_tokens=1600, cancel_check=cancel_check)


def _build_prompt_meta(task: dict, st: dict, upstream: list[dict], db=None) -> tuple[dict, str]:
    meta = {
        "kind": "execute",
        "title": st.get("title"),
        "description": st.get("description"),
        "role": st.get("assigned_role"),
        "deliverable": st.get("deliverable"),
        "acceptance": st.get("acceptance"),
        "upstream": upstream,
    }
    plan = loads(task.get("plan_json"), {}) or {}
    extra = _find_subtask_extra(plan, st.get("sort_order"))
    eda_args = st.get("eda_args") or loads(st.get("eda_args_json"), []) or extra.get("eda_args") or []
    verify_args = st.get("verify_args") or loads(st.get("verify_args_json"), []) or extra.get("verify_args") or []
    if eda_args:
        meta["eda_args"] = eda_args
    if verify_args:
        meta["verify_args"] = verify_args
    project = _target_project(task)
    if project:
        meta["eda_project"] = project

    prompt = "\n".join([
        f"任务：{meta['title']}",
        f"说明：{meta['description'] or ''}",
        f"负责角色：{meta['role'] or '执行者'}",
        f"交付产物：{meta['deliverable'] or ''}",
        f"验收标准：{meta['acceptance'] or ''}",
        "上游交接产物：" + (dumps(upstream) if upstream else "（无，直接依据需求规格书）"),
    ])
    if db is not None:
        try:
            from ..services.knowledge import knowledge_context
            ctx = knowledge_context(db, task["id"])
            if ctx:
                prompt += "\n" + ctx
        except Exception:
            pass
    return meta, prompt


def execute_task(registry, db, config, task) -> dict:
    """执行根任务下的全部子任务。返回 {"ok": bool, "error": str}。"""
    subtasks = db.query("SELECT * FROM tasks WHERE parent_id = ? AND kind = 'subtask' ORDER BY sort_order, id", (task["id"],))
    if not subtasks:
        return {"ok": False, "error": "没有可执行的子任务"}

    order = _topo_order(subtasks)
    if order is None:
        return {"ok": False, "error": "子任务依赖存在环，无法执行"}

    policy = execution_policy(db, config)
    concurrency = max(1, min(int(policy.get("concurrency") or 1), len(subtasks)))
    max_attempts = max(1, int(policy.get("max_attempts") or 1))
    max_calls = int(policy.get("max_calls_per_task") or 0)

    by_id = {s["id"]: s for s in subtasks}
    deps_of: dict[str, list[str]] = {}
    for s in subtasks:
        deps = loads(s.get("depends_on_json"), []) or []
        deps_of[s["id"]] = [d for d in deps if isinstance(d, str)]

    # 断点续跑：保留已成功且有结果的子任务，只重置未完成/失败的
    completed: dict[str, str] = {}
    for s in subtasks:
        if s.get("status") == "completed" and s.get("result_text"):
            completed[s["id"]] = s.get("result_text") or ""
            continue
        db.execute("UPDATE tasks SET result_text = NULL, error = NULL, status = 'pending' WHERE id = ?", (s["id"],))
        s["status"] = "pending"
        s["result_text"] = None
        s["error"] = None

    # 依赖缺失（引用了不存在的子任务）→ 直接阻断该子任务
    for sid in order:
        missing = [d for d in deps_of[sid] if d not in by_id]
        if missing:
            err = f"依赖的子任务未完成：{missing[0]}"
            db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (err, sid))
            db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (err, task["id"]))
            return {"ok": False, "error": err}

    pending = [sid for sid in order if sid not in completed]
    stop_event = threading.Event()
    running: dict = {}
    failure: dict | None = None
    interrupted_state: dict | None = None
    # 串行也用 1 个线程的池：Future 语义统一，wait() 可直接用；并发度即最大并行数
    pool: ThreadPoolExecutor | None = None
    if pending:
        pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="wb-subtask")

    def _run_worker(sid: str, upstream: list[dict]) -> dict:
        st = by_id[sid]
        result, error, attempts, evidence = _run_subtask_with_retry(
            registry, db, config, task, st, upstream,
            max_attempts=max_attempts, max_calls=max_calls, stop_event=stop_event,
        )
        if result is not None:
            return {"kind": "completed", "sid": sid, "text": result.text or "", "attempts": attempts,
                    "evidence": getattr(result, "evidence", None)}
        if error == "任务已中止":
            return {"kind": "aborted", "sid": sid, "error": error, "attempts": attempts}
        if error.startswith(_CALL_LIMIT_PREFIX):
            return {"kind": "call_limit", "sid": sid, "error": error, "attempts": attempts, "evidence": evidence}
        interrupted = _task_interrupted(db, task["id"])
        if interrupted:
            return {"kind": "interrupted", "sid": sid, "error": error, "interrupted": interrupted, "attempts": attempts}
        return {"kind": "failed", "sid": sid, "error": error, "attempts": attempts, "evidence": evidence}

    try:
        while True:
            interrupted = _task_interrupted(db, task["id"])
            if interrupted and interrupted_state is None and failure is None:
                interrupted_state = {"interrupted": interrupted}
                stop_event.set()

            # 调度：依赖全部完成的待运行子任务按顺序补足并发位
            if failure is None and interrupted_state is None:
                for sid in list(pending):
                    if len(running) >= concurrency:
                        break
                    if all(dep in completed for dep in deps_of[sid]):
                        pending.remove(sid)
                        db.execute("UPDATE tasks SET status = 'running', error = NULL WHERE id = ?", (sid,))
                        upstream = [{"title": by_id[d].get("title"), "role": by_id[d].get("assigned_role"),
                                     "result": completed.get(d, "")} for d in deps_of[sid]]
                        fut = pool.submit(_run_worker, sid, upstream)
                        running[fut] = sid

            if not running:
                if failure is not None or interrupted_state is not None:
                    break
                if not pending:
                    break
                # 理论上拓扑序保证不会走到这里；兜底阻断，避免死循环
                err = "子任务依赖未满足，无法继续调度"
                db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (err, task["id"]))
                return {"ok": False, "error": err}

            done_futs, _ = wait(list(running.keys()), return_when=FIRST_COMPLETED)
            for fut in done_futs:
                sid = running.pop(fut)
                outcome = fut.result()
                st = by_id[sid]
                kind = outcome["kind"]
                if kind == "completed":
                    db.execute("UPDATE tasks SET status = 'completed', result_text = ?, error = NULL, evidence_json = ? WHERE id = ?",
                               (outcome["text"], _evidence_json(outcome.get("evidence")), sid))
                    st["status"] = "completed"
                    st["result_text"] = outcome["text"]
                    st["error"] = None
                    completed[sid] = outcome["text"]
                elif kind == "interrupted":
                    interrupted_state = {"interrupted": outcome.get("interrupted") or "cancelled",
                                         "error": outcome.get("error") or "", "sid": sid}
                    stop_event.set()
                elif kind in ("failed", "call_limit"):
                    if failure is None:
                        failure = {"sid": sid, "error": outcome.get("error") or "子任务执行失败",
                                   "evidence": outcome.get("evidence")}
                    stop_event.set()
                else:  # aborted：兄弟子任务失败/中断后主动中止，回到待执行
                    db.execute("UPDATE tasks SET status = 'pending', error = ? WHERE id = ?",
                               (truncate(outcome.get("error") or "已中止", 500), sid))
                    st["status"] = "pending"
                    st["error"] = outcome.get("error") or "已中止"
                    if sid not in pending:
                        pending.append(sid)

        if failure is not None:
            sid = failure["sid"]
            st = by_id[sid]
            error = failure["error"]
            db.execute("UPDATE tasks SET status = 'blocked', error = ?, evidence_json = COALESCE(?, evidence_json) WHERE id = ?",
                       (truncate(error, 500), _evidence_json(failure.get("evidence")), sid))
            db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?",
                       (f"子任务「{st['title']}」失败：{truncate(error, 300)}", task["id"]))
            return {"ok": False, "error": error or "子任务执行失败"}

        if interrupted_state is not None:
            interrupted = interrupted_state["interrupted"]
            error = interrupted_state.get("error") or ("任务已取消" if interrupted == "cancelled" else "任务已暂停")
            sid = interrupted_state.get("sid")
            if sid:
                status = "cancelled" if interrupted == "cancelled" else "pending"
                db.execute("UPDATE tasks SET status = ?, error = ? WHERE id = ?",
                           (status, truncate(error, 500), sid))
            return {"ok": False, "error": error, "interrupted": interrupted}

        if pending:
            # 未调度完（例如因中断中止）不应算成功
            return {"ok": False, "error": "存在未完成的子任务"}
        return {"ok": True, "error": ""}
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)


def run_subtask_once(registry, db, config, task, st: dict, upstream: list[dict] | None = None):
    """对单个子任务发起一次能力调用（不重试），返回 AdapterResult。"""
    capability = st.get("capability") or "text"
    meta, prompt = _build_prompt_meta(task, st, upstream or [], db)
    req = _build_request(capability, meta, prompt, None)
    return registry.run(capability, req, task_id=task["id"], subtask_id=st["id"], attempt=1)


def _run_subtask_with_retry(registry, db, config, task, st: dict, upstream: list[dict],
                            max_attempts: int | None = None, max_calls: int = 0,
                            stop_event: threading.Event | None = None):
    capability = st.get("capability") or "text"
    meta, prompt = _build_prompt_meta(task, st, upstream, db)

    def _cancelled() -> bool:
        if _task_interrupted(db, task["id"]):
            return True
        return bool(stop_event is not None and stop_event.is_set())

    req = _build_request(capability, meta, prompt, _cancelled)

    if max_attempts is None:
        max_attempts = max(1, int(getattr(config, "max_attempts", 3)))
    max_attempts = max(1, int(max_attempts))
    last_error = ""
    last_evidence = None
    for attempt in range(1, max_attempts + 1):
        interrupted = _task_interrupted(db, task["id"])
        if interrupted:
            return None, ("任务已取消" if interrupted == "cancelled" else "任务已暂停"), attempt, last_evidence
        if stop_event is not None and stop_event.is_set():
            return None, "任务已中止", attempt, last_evidence
        if max_calls and _calls_used(db, task["id"]) >= max_calls:
            return None, f"{_CALL_LIMIT_PREFIX}（{max_calls} 次），已停止以避免死循环", attempt, last_evidence
        result = registry.run(capability, req, task_id=task["id"], subtask_id=st["id"], attempt=attempt)
        if result.ok:
            return result, "", attempt, getattr(result, "evidence", None)
        last_evidence = getattr(result, "evidence", None) or last_evidence
        last_error = result.error or "未知错误"
        if _non_retryable(last_error):
            break
        if max_calls and _calls_used(db, task["id"]) >= max_calls:
            return None, f"{_CALL_LIMIT_PREFIX}（{max_calls} 次），已停止以避免死循环", attempt, last_evidence
        if attempt < max_attempts:
            _interruptible_sleep(config.retry_backoff_sec * (2 ** (attempt - 1)), db, task["id"], stop_event)
    return None, last_error, max_attempts, last_evidence


def _evidence_json(evidence) -> str | None:
    """把证据对象序列化为入库 JSON（超大时截断），没有证据返回 None。"""
    if not evidence:
        return None
    try:
        return truncate(dumps(evidence), 60000)
    except Exception:
        return None


def _find_subtask_extra(plan: dict, index: int | None) -> dict:
    subs = (plan or {}).get("subtasks") or []
    if index is None or index < 0 or index >= len(subs):
        return {}
    return subs[index] or {}


def _topo_order(subtasks: list[dict]) -> list[str] | None:
    pending = {s["id"]: set(loads(s.get("depends_on_json"), []) or []) for s in subtasks}
    order: list[str] = []
    while pending:
        ready = [sid for sid, deps in pending.items() if not (deps & set(pending))]
        if not ready:
            return None
        # 同批就绪的按原 sort_order 稳定排序
        ready.sort(key=lambda sid: next(i for i, s in enumerate(subtasks) if s["id"] == sid))
        for sid in ready:
            order.append(sid)
            pending.pop(sid)
    return order

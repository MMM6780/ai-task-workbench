"""调度执行器：按依赖顺序执行子任务，失败按指数退避重试，结果写回 tasks。

- 依赖：depends_on 里的子任务必须 completed 才会调度。
- 重试：最多 max_attempts 次；配置类错误（没给 EDA 动作参数、缺 Key、协议不支持）不重试。
- 上游输入：把依赖子任务的结果作为「上游交接产物」传给下游（只传结构化产物，不传聊天记录）。
- 任一子任务最终失败 → 根任务 blocked，已成功的保留结果，不继续调度后续。
"""
from __future__ import annotations

import time

from ..adapters.base import AdapterRequest
from ..util import dumps, loads, truncate

_NON_RETRYABLE = ("动作参数为空", "回读校验", "未检测到", "缺少接口地址", "暂只支持", "无可用密钥", "密钥解密失败", "没有可用于")


def _non_retryable(error: str) -> bool:
    return any(k in (error or "") for k in _NON_RETRYABLE)


def execute_task(registry, db, config, task: dict) -> dict:
    """执行根任务下的全部子任务。返回 {"ok": bool, "error": str}。"""
    subtasks = db.query("SELECT * FROM tasks WHERE parent_id = ? AND kind = 'subtask' ORDER BY sort_order, id", (task["id"],))
    if not subtasks:
        return {"ok": False, "error": "没有可执行的子任务"}

    order = _topo_order(subtasks)
    if order is None:
        return {"ok": False, "error": "子任务依赖存在环，无法执行"}

    by_id = {s["id"]: s for s in subtasks}
    # 每次重新执行前清空旧结果
    db.execute("UPDATE tasks SET result_text = NULL, error = NULL, status = 'pending' WHERE parent_id = ? AND kind = 'subtask'", (task["id"],))

    for sid in order:
        st = by_id[sid]
        deps = loads(st.get("depends_on_json"), []) or []
        upstream = []
        for dep_id in deps:
            dep = by_id.get(dep_id)
            if not dep or dep.get("status") != "completed":
                err = f"依赖的子任务未完成：{dep.get('title') if dep else dep_id}"
                db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (err, sid))
                db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (err, task["id"]))
                return {"ok": False, "error": err}
            upstream.append({"title": dep.get("title"), "role": dep.get("assigned_role"), "result": dep.get("result_text") or ""})

        db.execute("UPDATE tasks SET status = 'running', error = NULL WHERE id = ?", (sid,))
        result, error, attempts = _run_subtask_with_retry(registry, db, config, task, st, upstream)
        if result is None:
            db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?", (truncate(error, 500), sid))
            db.execute("UPDATE tasks SET status = 'blocked', error = ? WHERE id = ?",
                       (f"子任务「{st['title']}」失败：{truncate(error, 300)}", task["id"]))
            return {"ok": False, "error": error or "子任务执行失败"}
        db.execute("UPDATE tasks SET status = 'completed', result_text = ?, error = NULL WHERE id = ?", (result.text or "", sid))

    return {"ok": True, "error": ""}


def _run_subtask_with_retry(registry, db, config, task, st: dict, upstream: list[dict]):
    capability = st.get("capability") or "text"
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
    if extra.get("eda_args"):
        meta["eda_args"] = extra["eda_args"]
    if extra.get("verify_args"):
        meta["verify_args"] = extra["verify_args"]

    prompt = "\n".join([
        f"任务：{meta['title']}",
        f"说明：{meta['description'] or ''}",
        f"负责角色：{meta['role'] or '执行者'}",
        f"交付产物：{meta['deliverable'] or ''}",
        f"验收标准：{meta['acceptance'] or ''}",
        "上游交接产物：" + (dumps(upstream) if upstream else "（无，直接依据需求规格书）"),
    ])
    req = AdapterRequest(capability=capability, prompt=prompt, meta=meta, max_tokens=1600)

    max_attempts = max(1, int(config.max_attempts))
    last_error = ""
    for attempt in range(1, max_attempts + 1):
        result = registry.run(capability, req, task_id=task["id"], subtask_id=st["id"], attempt=attempt)
        if result.ok:
            return result, "", attempt
        last_error = result.error or "未知错误"
        if _non_retryable(last_error):
            break
        if attempt < max_attempts:
            time.sleep(config.retry_backoff_sec * (2 ** (attempt - 1)))
    return None, last_error, max_attempts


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

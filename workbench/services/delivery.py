"""交付包自动打包：任务完成后，把交付说明、需求、方案、报告、子任务结果与证据打成一个 zip。

结构（全部为 UTF-8 文本/JSON，便于验收与追溯）：
  00_交付说明.md
  01_需求规格.json
  02_方案.json
  03_交付报告.md
  04_审批记录.json
  05_知识库清单.json
  subtasks/NN_<角色>_<标题>.md
  evidence/<NN>_<子任务>.json
  evidence/executions.json
  manifest.json            （各文件 sha256、证据统计、生成时间与版本）

约束：仅「已完成」的任务可导出；纯标准库；文件名做安全化处理（zip 内不含非法字符与路径穿越）。
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

from .. import __version__
from ..domain import stages as S
from ..util import dumps, now_iso

_BAD_CHARS = '<>:"/\\|?*'


def _safe(name: str, fallback: str = "item", limit: int = 40) -> str:
    """zip 内文件名安全化：替换非法字符与控制字符，去除首尾空格与点，限长。"""
    text = "".join("_" if (c in _BAD_CHARS or ord(c) < 32) else c for c in str(name or ""))
    text = text.strip(" .")
    return (text or fallback)[:limit]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


def _subtask_markdown(index: int, sub: dict) -> str:
    ev = sub.get("evidence")
    lines = [
        f"# {index}. {sub.get('title') or '子任务'}", "",
        f"- 角色：{sub.get('assigned_role') or '—'}",
        f"- 能力：{sub.get('capability') or 'text'}",
        f"- 状态：{sub.get('status') or ''}",
        f"- 交付物：{sub.get('deliverable') or '—'}",
        f"- 验收标准：{sub.get('acceptance') or '—'}", "",
        "## 执行结果", "",
        str(sub.get("result_text") or "（无结果）"), "",
    ]
    if sub.get("error"):
        lines += ["## 失败原因", "", str(sub["error"]), ""]
    if isinstance(ev, dict):
        verified = ev.get("verified")
        lines += [
            "## 原始证据", "",
            f"- 类型：{ev.get('kind') or '—'}",
            f"- 回读校验：{'通过' if verified is True else ('未通过' if verified is False else '不适用')}",
            f"- 记录时间：{ev.get('checked_at') or '—'}", "",
            "```json", json.dumps(ev, ensure_ascii=False, indent=2), "```", "",
        ]
    return "\n".join(lines)


def build_bundle(wb, task_id: str) -> tuple[str, bytes, dict]:
    """生成交付包 zip。返回 (文件名, zip 字节, manifest)；任务不存在抛 LookupError，未完成抛 ValueError。"""
    task = wb.task_detail(task_id)
    if not task:
        raise LookupError("任务不存在")
    if task.get("stage") != S.STAGE_COMPLETED:
        raise ValueError("任务尚未完成（需到达「已完成」），暂不能导出交付包")

    generated_at = now_iso()
    files: list[tuple[str, bytes]] = []

    # 1) 需求 / 方案 / 报告 / 审批 / 知识库清单
    files.append(("01_需求规格.json", _json_bytes(task.get("spec") or {})))
    files.append(("02_方案.json", _json_bytes(task.get("plan") or {})))
    try:
        report_md = wb.report_markdown(task_id)
    except Exception as exc:  # 报告生成失败不阻断打包，但把原因写进包内
        report_md = f"# {task.get('title') or ''}\n\n（报告生成失败：{type(exc).__name__}：{exc}）\n"
    files.append(("03_交付报告.md", report_md.encode("utf-8")))
    files.append(("04_审批记录.json", _json_bytes(task.get("approvals") or [])))
    knowledge = [{k: v for k, v in item.items() if k != "content"} for item in (task.get("knowledge") or [])]
    files.append(("05_知识库清单.json", _json_bytes(knowledge)))

    # 2) 子任务结果 + 证据
    subs = task.get("subtasks") or []
    evidence_count = 0
    verified_count = 0
    for i, sub in enumerate(subs, 1):
        title = _safe(sub.get("title"), f"subtask_{i}")
        files.append((f"subtasks/{i:02d}_{title}.md", _subtask_markdown(i, sub).encode("utf-8")))
        ev = sub.get("evidence")
        if isinstance(ev, dict):
            evidence_count += 1
            if ev.get("verified") is True:
                verified_count += 1
            files.append((f"evidence/{i:02d}_{_safe(sub.get('id'), 'subtask')}.json", _json_bytes(ev)))

    # 3) 调用日志中的证据（含失败尝试：写入回读失败等）
    executions = []
    executions_with_evidence = 0
    for e in (task.get("executions") or []):
        ev = e.get("evidence")
        if not isinstance(ev, dict):
            continue
        executions_with_evidence += 1
        executions.append({
            "execution_id": e.get("id"),
            "subtask_id": e.get("subtask_id"),
            "capability": e.get("capability"),
            "provider_name": e.get("provider_name"),
            "attempt": e.get("attempt"),
            "status": e.get("status"),
            "error": e.get("error"),
            "started_at": e.get("started_at"),
            "finished_at": e.get("finished_at"),
            "evidence": ev,
        })
    files.append(("evidence/executions.json", _json_bytes(executions)))

    # 4) 交付说明（放在最前）
    lines = [
        f"# 交付包 · {task.get('title') or ''}", "",
        f"- 任务编号：{task.get('id')}",
        f"- 团队：{task.get('team_name') or '—'}",
        f"- 状态：{task.get('stage_label') or ''} / {task.get('status_label') or ''}",
        f"- 打包时间：{generated_at}",
        f"- 生成程序：AI 任务工作台 v{__version__}", "",
        "## 交付说明", "",
        str((task.get("report") or {}).get("summary") or "（无）"), "",
        "## 包内清单", "",
        "- `00_交付说明.md`：本文件",
        "- `01_需求规格.json`：意图理解后的需求规格书",
        "- `02_方案.json`：任务拆解方案（含参考案例，标注「参考非证据」）",
        "- `03_交付报告.md`：最终交付报告",
        "- `04_审批记录.json`：四级审批记录（通过 / 驳回 / 补充 / 介入 / 取消）",
        "- `05_知识库清单.json`：任务挂载的参考资料清单（不含正文）",
        f"- `subtasks/`：{len(subs)} 个子任务的结果与证据摘要",
        "- `evidence/`：原始证据（EDA 写入回读校验、DRC/DFM 报告等），含 `executions.json`",
        "- `manifest.json`：各文件 sha256 清单与证据统计", "",
        "## 证据统计", "",
        f"- 带证据子任务：{evidence_count}（其中回读校验通过 {verified_count}）",
        f"- 带证据调用：{executions_with_evidence}", "",
    ]
    files.insert(0, ("00_交付说明.md", "\n".join(lines).encode("utf-8")))

    manifest = {
        "schema": 1,
        "generated_at": generated_at,
        "app_version": __version__,
        "task_id": task.get("id"),
        "title": task.get("title"),
        "stage": task.get("stage"),
        "files": [{"path": path, "bytes": len(data), "sha256": _sha256(data)} for path, data in files],
        "evidence": {
            "subtasks_with_evidence": evidence_count,
            "subtasks_verified": verified_count,
            "executions_with_evidence": executions_with_evidence,
        },
    }
    manifest_bytes = _json_bytes(manifest)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in files:
            zf.writestr(path, data)
        zf.writestr("manifest.json", manifest_bytes)

    filename = f"交付包-{_safe(task.get('title'), 'task', 30)}-{task_id}.zip"
    return filename, buf.getvalue(), manifest

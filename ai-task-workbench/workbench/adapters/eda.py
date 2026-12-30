"""EDA 设计能力适配器：对接本机 easyeda-agent CLI。

约定：
- 属于本地工具能力，不消耗外部 API Key。
- 可执行文件按 config.eda_executable 解析（PATH 或绝对路径）。
- 流程层必须在 meta["eda_args"] 给出具体动作；写入类动作还必须给出 meta["verify_args"]
  （保存 → 重载 → 回读校验），没有回读校验的写入直接拒绝，避免“回执成功 ≠ 真的改对”。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from ..util import now_iso, truncate
from .base import Adapter, AdapterRequest, AdapterResult


class EDAAdapter(Adapter):
    adapter_type = "eda"
    needs_key = False

    def __init__(self, provider: dict, executable: str = "easyeda", env_probe=None):
        super().__init__(provider)
        self.executable = executable
        self.env_probe = env_probe

    def _resolved_exe(self) -> str | None:
        exe = (self.executable or "").strip()
        if not exe:
            return None
        if Path(exe).exists():
            return exe
        found = shutil.which(exe)
        if found:
            return found
        if exe.lower() in ("easyeda", "easyeda.exe"):
            # 与 eda_env 保持一致：默认名在 PATH 找不到时尝试常见安装目录（Qoder 工具目录）
            try:
                from ..services.eda_env import _auto_detect_executable
                detected = _auto_detect_executable()
                if detected:
                    return detected
            except Exception:
                pass
        return None

    def available(self) -> tuple[bool, str]:
        if self.env_probe is not None:
            try:
                info = self.env_probe.check()
            except Exception:
                info = None
            if isinstance(info, dict):
                if info.get("ready"):
                    return True, ""
                summary = str(info.get("summary") or "EDA 环境未就绪").replace("未就绪：", "", 1)
                fixes = [f for f in (info.get("fixes") or []) if f]
                hint = "；".join(fixes[:2])
                msg = f"EDA 环境未就绪：{summary}"
                if hint:
                    msg += f"。修复：{hint}"
                return False, msg
        if not self._resolved_exe():
            return False, f"未检测到 easyeda CLI（配置值：{self.executable}），请先安装并启动 EasyEDA Pro 与连接器"
        return True, ""

    def _exec(self, exe: str, args: list[str], timeout: float | None):
        """执行一次 easyeda 命令，返回 (returncode, output_text, error_text)。"""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            proc = subprocess.run(
                [exe, *args], capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, creationflags=flags,
            )
        except subprocess.TimeoutExpired:
            return -1, "", f"EDA 命令超时（{timeout}s）"
        except Exception as exc:
            return -1, "", f"{type(exc).__name__}：{exc}"
        output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return proc.returncode, output, ""

    def _current_projects(self, exe: str, timeout: float | None = None) -> list[str]:
        """读取 EasyEDA 当前打开窗口的工程名（来自 `easyeda health` 的 JSON）。"""
        rc, output, err = self._exec(exe, ["health"], min(timeout or 20, 20))
        if err or rc != 0:
            return []
        idx = output.find("{")
        if idx < 0:
            return []
        try:
            obj, _end = json.JSONDecoder().raw_decode(output, idx)
        except ValueError:
            return []
        windows = (((obj or {}).get("found") or {}).get("raw") or {}).get("windows") or []
        names: list[str] = []
        for w in windows:
            name = str(((w or {}).get("context") or {}).get("projectName") or "").strip()
            if name and name not in names:
                names.append(name)
        return names

    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:
        ok, why = self.available()
        if not ok:
            return AdapterResult(False, error=why)
        exe = self._resolved_exe()
        if not exe:
            return AdapterResult(False, error=f"未检测到 easyeda CLI（配置值：{self.executable}），请先安装并启动 EasyEDA Pro 与连接器")
        target = str(req.meta.get("eda_project") or "").strip()
        if target:
            projects = self._current_projects(exe, req.timeout)
            if projects and target not in projects:
                return AdapterResult(
                    False,
                    error=f"EasyEDA 当前打开的工程是「{'、'.join(projects)}」，不是任务目标工程「{target}」："
                          "请先在 EasyEDA Pro 中打开目标工程，再执行 EDA 动作",
                )
        args = [str(a) for a in (req.meta.get("eda_args") or [])]
        if not args:
            return AdapterResult(False, error="EDA 动作参数为空：流程需要给出具体命令（如 status / 读取 / 写入动作）")
        write = _is_write(args)
        if write and not req.meta.get("verify_args"):
            return AdapterResult(False, error="写入类 EDA 动作未提供回读校验参数，拒绝执行（必须保存→重载→回读验证）")
        rc, output, exec_err = self._exec(exe, args, req.timeout)
        if exec_err:
            return AdapterResult(False, error=exec_err, evidence=_action_evidence(args, rc, output, write=write))
        if rc != 0:
            return AdapterResult(
                False, error=f"EDA 命令失败（退出码 {rc}）：{output.strip()[:400]}",
                evidence=_action_evidence(args, rc, output, write=write),
            )
        if not write:
            # 读取 / 状态 / DRC 报告类动作：输出若为 JSON 则结构化入库，作为证据链的一环
            return AdapterResult(True, text=output.strip(), evidence=_action_evidence(args, rc, output, write=False))

        # 写入成功 → 立即执行 verify_args 回读校验；回读失败按失败处理，证据照样落库
        verify_args = [str(a) for a in (req.meta.get("verify_args") or [])]
        vrc, voutput, verr = self._exec(exe, verify_args, req.timeout)
        evidence = {
            "kind": "eda_write_verify",
            "action_args": args,
            "verify_args": verify_args,
            "write": _output_evidence(rc, output),
            "verify": _output_evidence(vrc, voutput, error=verr),
            "verified": (not verr) and vrc == 0,
            "checked_at": now_iso(),
        }
        if evidence["verified"]:
            return AdapterResult(
                True,
                text=(output.strip() + ("\n--- 回读校验 ---\n" + voutput.strip() if voutput.strip() else "")).strip(),
                tokens_in=0, tokens_out=0,
                evidence=evidence,
            )
        detail = truncate(verr or voutput.strip() or f"退出码 {vrc}", 300)
        return AdapterResult(
            False,
            error=f"EDA 写入后回读校验失败（退出码 {vrc}）：{detail}",
            evidence=evidence,
        )


# 顶层命令里天然只读的组（读状态 / 诊断 / 只读查询 / 文档导出）
_READ_ONLY_GROUPS = {
    "actions", "api", "audit", "blocks", "completion", "health", "help",
    "plugin", "selection", "version",
}
# 这些组的子命令默认按「写」处理，只有下面显式列出的读子命令才算读；
# 不在名单里的子命令一律保守地当写（宁可多要一次回读校验，也不能漏判）。
_GROUP_READ_SUBS = {
    "board": {"list", "current"},
    "doc": {"ls", "ready", "source"},
    "project": {"info", "find", "doc"},
    "pcb": {"board-info", "check", "dfm", "drc", "drc-rules", "dump", "docs",
            "export-3d", "export-dsn", "enclosure", "escape-plan"},
    "sch": {"check", "drc", "export-image", "clusters", "connectivity",
            "connectivity-diff", "design-diff", "designator-geometry",
            "attribute-inspect", "bridge-check"},
    "lib": {"search", "by-lcsc", "datasheet", "libraries", "common"},
    "debug": {"connector-logs"},
    "bom": {"export", "enrich"},
    "spec": {"show", "validate"},
    "workflow": {"status", "pages"},
    "view": {"fit", "region", "zoom"},
    "editor": {"panels"},
    "daemon": {"status", "health"},
    "skill": {"list", "show", "status", "inspect", "path"},
    "notify": set(),
}
# 其余顶层组（pcb/sch/call/apply/update/web/...）没有显式读子命令的，默认写。
_TOP_LEVEL_GROUPS = (
    _READ_ONLY_GROUPS | set(_GROUP_READ_SUBS)
    | {"apply", "call", "daemon", "debug", "update", "web", "workflow", "skill"}
)
_WRITE_VERBS = (
    "write", "place", "route", "add", "delete", "remove", "set", "save",
    "create", "update", "connect", "move",
)


def _is_write(args: list[str]) -> bool:
    """判断 EDA 动作是否属于写入类（需要保存→重载→回读校验）。

    优先按 easyeda CLI 的「顶层命令 + 子命令」白名单判定，避免 `offset`、
    `reset`、`dataset` 这类含 set 字样的读命令被误判；找不到已知顶层命令时
    （如测试/自定义可执行文件用 `-c` 传脚本）回退到旧的关键词子串判定。
    """
    tokens = [str(a).strip() for a in args if str(a).strip()]
    lower = [t.lower() for t in tokens]
    group_idx = next((i for i, t in enumerate(lower) if t in _TOP_LEVEL_GROUPS), None)
    if group_idx is None:
        joined = " ".join(lower)
        return any(v in joined for v in _WRITE_VERBS)
    group = lower[group_idx]
    if group in _READ_ONLY_GROUPS:
        return False
    sub = next((t for t in lower[group_idx + 1:] if not t.startswith("-")), "")
    return sub not in _GROUP_READ_SUBS.get(group, set())


def _try_json(text: str):
    """输出能解析成 JSON 时返回结构化对象（dict/list），否则返回 None。"""
    raw = (text or "").strip()
    if not raw or raw[0] not in "[{":
        return None
    start, end = raw.find("{"), raw.rfind("}")
    candidates = [raw]
    if start != -1 and end > start:
        candidates.append(raw[start:end + 1])
    for cand in candidates:
        try:
            parsed = json.loads(cand)
        except ValueError:
            continue
        if isinstance(parsed, (dict, list)):
            return parsed
    return None


def _output_evidence(rc: int, output: str, error: str = "") -> dict:
    """把单次命令的输出整理成证据条目：保留退出码、截断文本、能解析的 JSON。"""
    item: dict = {"exit_code": rc, "ok": rc == 0, "output": truncate((output or "").strip(), 4000)}
    if error:
        item["error"] = truncate(error, 500)
    parsed = _try_json(output)
    if parsed is not None:
        item["json"] = parsed
    return item


def _action_evidence(args: list[str], rc: int, output: str, write: bool) -> dict:
    return {
        "kind": "eda_write" if write else "eda_action",
        "action_args": args,
        "exit_code": rc,
        "ok": rc == 0,
        "output": truncate((output or "").strip(), 4000),
        **({"json": _try_json(output)} if _try_json(output) is not None else {}),
        "checked_at": now_iso(),
    }

"""EDA 设计能力适配器：对接本机 easyeda-agent CLI。

约定：
- 属于本地工具能力，不消耗外部 API Key。
- 可执行文件按 config.eda_executable 解析（PATH 或绝对路径）。
- 流程层必须在 meta["eda_args"] 给出具体动作；写入类动作还必须给出 meta["verify_args"]
  （保存 → 重载 → 回读校验），没有回读校验的写入直接拒绝，避免“回执成功 ≠ 真的改对”。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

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
        return shutil.which(exe)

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

    def run(self, req: AdapterRequest, api_key: str | None = None) -> AdapterResult:
        ok, why = self.available()
        if not ok:
            return AdapterResult(False, error=why)
        args = [str(a) for a in (req.meta.get("eda_args") or [])]
        if not args:
            return AdapterResult(False, error="EDA 动作参数为空：流程需要给出具体命令（如 status / 读取 / 写入动作）")
        if _is_write(args) and not req.meta.get("verify_args"):
            return AdapterResult(False, error="写入类 EDA 动作未提供回读校验参数，拒绝执行（必须保存→重载→回读验证）")
        exe = self._resolved_exe()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            proc = subprocess.run(
                [exe, *args], capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=req.timeout, creationflags=flags,
            )
        except subprocess.TimeoutExpired:
            return AdapterResult(False, error=f"EDA 命令超时（{req.timeout}s）")
        except Exception as exc:
            return AdapterResult(False, error=f"{type(exc).__name__}：{exc}")
        output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        if proc.returncode != 0:
            return AdapterResult(False, error=f"EDA 命令失败（退出码 {proc.returncode}）：{output.strip()[:400]}")
        return AdapterResult(True, text=output.strip(), tokens_in=0, tokens_out=0)


def _is_write(args: list[str]) -> bool:
    write_verbs = ("write", "place", "route", "add", "delete", "remove", "set", "save", "create", "update", "connect", "move")
    joined = " ".join(args).lower()
    return any(v in joined for v in write_verbs)

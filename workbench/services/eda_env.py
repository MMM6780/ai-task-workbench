"""EDA 运行环境探测：检测 easyeda-agent CLI、daemon、连接器与宿主兼容性。

探测结果是一个纯 dict（可直接作为接口响应），包含：
- ready / status / status_label / summary：是否就绪与一句话结论；
- cli / daemon / connector / host：各部分细节；
- checks：easyeda health 返回的原始检查项（name/status/detail/fix）；
- fixes：按顺序去重的修复指引列表（未就绪时非空）；
- checked_at / executable / resolved_path。

设计约束：
- 只用标准库；任何异常都收敛为「未就绪 + 修复指引」，不向上抛出；
- 所有子进程调用都带超时，不阻塞界面与任务执行；
- 探测结果由 EdaEnvProbe 缓存（默认 15 秒），服务启动时后台探测一次。
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..util import now_iso, truncate

#: 探测超时（秒）：本地 CLI 正常几十毫秒内返回，超时即视为不可用
VERSION_TIMEOUT = 3.0
HEALTH_TIMEOUT = 6.0
#: 探测结果缓存时长（秒）
DEFAULT_TTL = 15.0

_FIX_CLI = (
    "安装 easyeda-agent CLI，或在「运行环境」页把 easyeda 可执行文件设为 easyeda.exe 的完整路径；"
    "安装后运行 `easyeda --version` 确认可执行"
)
_FIX_DAEMON = "启动本地 daemon：运行 `easyeda daemon start`（或直接执行任意 easyeda 命令会自动在后台拉起）"
_FIX_CONNECTOR = (
    "打开 EasyEDA Pro，确认扩展「EDA Agent Connector」已启用并开启「允许外部交互」，然后打开目标工程；"
    "若仍无连接，重新导入连接器 .eext 或在连接器菜单重连"
)
_FIX_HEALTH = "运行 `easyeda health` 查看原始输出；确认 127.0.0.1:60832-60841 未被其他程序占用"
_FIX_RESTART_DAEMON = "重启 daemon 使其与当前 CLI 同版：先运行 `easyeda daemon stop`，再运行 `easyeda daemon start`"
_FIX_STALE_CONNECTOR = (
    "连接器版本过旧（与 CLI 主次版本不一致）：在 EasyEDA「高级 → 扩展管理器 → 已安装」先卸载旧连接器，"
    "再导入与当前 easyeda-agent 匹配的 easyeda-agent-connector.eext（CLI 安装目录或 releases 页面可获取），"
    "然后完全退出并重新打开 EasyEDA，重新打开目标工程"
)
_FIX_PROJECT = "在 EasyEDA 里打开要操作的工程"


def _run_command(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    """执行外部命令并返回 (退出码, stdout, stderr)；超时/异常也收敛为结果而不抛出。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=flags,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        return -1, "", f"命令超时（{timeout:g}s）"
    except Exception as exc:
        return -1, "", f"{type(exc).__name__}：{exc}"


def _auto_detect_executable() -> str | None:
    """默认配置为 easyeda 且 PATH 中找不到时，尝试常见安装目录（Qoder 工具目录）。"""
    base = Path.home() / ".qoder-cn" / "tools" / "easyeda-agent"
    if not base.is_dir():
        return None
    candidates = list(base.glob("*/easyeda.exe")) + list(base.glob("*/easyeda"))
    if not candidates:
        return None

    def _key(path: Path):
        nums = re.findall(r"\d+", path.parent.name)
        return tuple(int(n) for n in nums) if nums else (0,)

    candidates.sort(key=_key, reverse=True)
    return str(candidates[0])


def _resolve_executable(executable: str) -> tuple[str | None, str]:
    """解析 easyeda 可执行文件：绝对路径优先，其次按 PATH 查找，默认名再尝试常见安装目录。"""
    exe = (executable or "").strip()
    if not exe:
        return None, "未配置 easyeda 可执行文件（eda_executable 为空）"
    if Path(exe).exists():
        return exe, ""
    found = shutil.which(exe)
    if found:
        return found, ""
    if exe.lower() in ("easyeda", "easyeda.exe"):
        detected = _auto_detect_executable()
        if detected:
            return detected, ""
    return None, f"未检测到 easyeda CLI（配置值：{exe}）"


def _parse_version(text: str) -> str:
    """从 `easyeda --version` 输出中提取版本号，例如 easyeda-agent v1.28.0 → v1.28.0。"""
    m = re.search(r"v?\d+\.\d+\.\d+[0-9A-Za-z.+\-]*", text or "")
    if m:
        return m.group(0)
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[0][:60] if lines else ""


def _parse_health(stdout: str) -> dict | None:
    """解析 `easyeda health` 的 JSON 输出（容忍 BOM 与前后杂讯）。"""
    text = (stdout or "").strip().lstrip("\ufeff")
    if not text:
        return None
    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _empty_result(executable: str) -> dict:
    return {
        "ready": False,
        "status": "not_ready",
        "status_label": "未就绪",
        "summary": "",
        "checked_at": now_iso(),
        "executable": (executable or "").strip(),
        "resolved_path": "",
        "cli": {"found": False, "version": "", "path": "", "error": ""},
        "daemon": {"running": False, "version": "", "port": None, "detail": "", "error": ""},
        "connector": {"connected": False, "windows": 0, "detail": "", "fix": ""},
        "host": {"verdict": "", "baseline": "", "recommended": "", "detail": ""},
        "project": {"open": False, "detail": "", "fix": ""},
        "warnings": [],
        "checks": [],
        "fixes": [],
    }


def _not_ready(result: dict, reason: str, fixes: list[str]) -> dict:
    """收口为未就绪：写入一句话结论与去重后的修复指引。"""
    result["ready"] = False
    result["status"] = "not_ready"
    result["status_label"] = "未就绪"
    result["summary"] = f"未就绪：{reason}"
    result["fixes"] = list(dict.fromkeys(str(f).strip() for f in fixes if f and str(f).strip()))
    return result


def _spawn_daemon(executable: str) -> bool:
    """后台拉起 easyeda daemon（detached，不阻塞、不等待）；成功发起返回 True。"""
    try:
        flags = 0
        if sys.platform == "win32":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            [executable, "daemon", "start"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags, close_fds=True,
        )
        return True
    except Exception:
        return False


def probe_eda(executable: str = "easyeda", runner=None, timeout: float = HEALTH_TIMEOUT) -> dict:
    """探测 EDA 运行环境。runner 可注入（测试用），默认走子进程。"""
    run = runner or _run_command
    result = _empty_result(executable)

    # 1) 可执行文件是否存在
    resolved, why = _resolve_executable(executable)
    if not resolved:
        result["cli"]["error"] = why
        return _not_ready(result, why, [_FIX_CLI])
    result["resolved_path"] = resolved
    result["cli"]["found"] = True
    result["cli"]["path"] = resolved

    # 2) CLI 版本
    rc, out, err = run([resolved, "--version"], VERSION_TIMEOUT)
    version = _parse_version((out or "") + "\n" + (err or ""))
    if rc != 0 or not version:
        raw = ((out or "") + " " + (err or "")).strip()
        result["cli"]["error"] = f"easyeda --version 执行失败（退出码 {rc}）：{truncate(raw, 200)}"
        return _not_ready(result, "easyeda CLI 无法获取版本", [
            "运行 `easyeda --version` 确认 CLI 可执行；若文件损坏或缺失，请重新安装 easyeda-agent CLI",
        ])
    result["cli"]["version"] = version

    # 3) 健康检查：daemon 与连接器
    rc, out, err = run([resolved, "health"], timeout)
    payload = _parse_health(out)
    if payload is None:
        raw = ((err or out or "")).strip()
        result["daemon"]["error"] = f"easyeda health 未返回有效 JSON（退出码 {rc}）{('：' + truncate(raw, 200)) if raw else ''}"
        return _not_ready(result, "easyeda daemon 状态未知（health 无法解析）", [_FIX_HEALTH])

    raw_checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    result["checks"] = [
        {
            "name": str(c.get("name") or ""),
            "status": str(c.get("status") or ""),
            "detail": str(c.get("detail") or ""),
            "fix": str(c.get("fix") or ""),
        }
        for c in raw_checks if isinstance(c, dict)
    ]
    by_name = {c["name"]: c for c in result["checks"] if c["name"]}

    found = payload.get("found") if isinstance(payload.get("found"), dict) else {}
    raw = found.get("raw") if isinstance(found.get("raw"), dict) else {}
    daemon_check = by_name.get("daemon") or {}
    daemon_ok = bool(found) and daemon_check.get("status") != "fail"
    result["daemon"].update({
        "running": daemon_ok,
        "version": str(raw.get("version") or ""),
        "port": found.get("port") or raw.get("port"),
        "detail": daemon_check.get("detail") or "",
    })
    if not daemon_ok:
        result["daemon"]["error"] = daemon_check.get("detail") or "easyeda daemon 未运行"
        result["connector"]["detail"] = "未检测（easyeda daemon 未运行）"
        result["host"]["detail"] = "未检测（easyeda daemon 未运行）"
        return _not_ready(result, "easyeda daemon 未运行", [daemon_check.get("fix") or _FIX_DAEMON])

    # 版本门禁：只有 daemon 与 CLI 不同版才阻塞（重启 daemon）；
    # 连接器版本落后属于诊断提示（easyeda health 明确「仅诊断,不阻塞 action」），记录到 warnings。
    vg = payload.get("versionGate") if isinstance(payload.get("versionGate"), dict) else {}
    findings = [f for f in (vg.get("findings") or []) if isinstance(f, dict)]

    def _blocking(f: dict) -> bool:
        return str(f.get("severity") or "").lower() not in ("", "ok", "info", "warn", "warning", "skipped")

    def _norm(v) -> str:
        return str(v or "").strip().lstrip("vV")

    cli_norm = _norm(vg.get("cli") or version)
    daemon_norm = _norm(vg.get("daemon") or raw.get("version"))
    daemon_findings = [f for f in findings if str(f.get("component") or "").lower() == "daemon"]
    connector_findings = [f for f in findings if str(f.get("component") or "").lower() == "connector"]
    daemon_blocked = any(_blocking(f) for f in daemon_findings) or (
        bool(cli_norm and daemon_norm) and cli_norm != daemon_norm
    )
    if daemon_blocked:
        reasons = [str(f.get("reason") or "") for f in daemon_findings if str(f.get("reason") or "")]
        detail = "；".join(reasons) or f"daemon（{vg.get('daemon') or daemon_norm or '?'}）与 CLI（{vg.get('cli') or cli_norm or '?'}）版本不一致"
        result["daemon"]["error"] = detail or (
            f"daemon（{vg.get('daemon') or '?'}）与 CLI（{vg.get('cli') or version}）版本不一致"
        )
        return _not_ready(result, "easyeda daemon 与 CLI 版本不一致", [_FIX_RESTART_DAEMON])

    warnings: list[str] = []
    for f in connector_findings:
        if str(f.get("severity") or "").lower() in ("", "ok", "info", "skipped"):
            continue
        reason = str(f.get("reason") or "").strip().splitlines()[0] if str(f.get("reason") or "").strip() else ""
        msg = "连接器版本与 easyeda-agent 不一致（仅诊断，不阻塞调用）"
        if reason:
            msg += "：" + reason
        msg += "；修复：" + _FIX_STALE_CONNECTOR
        warnings.append(msg)
    result["warnings"] = warnings

    # 4) 连接器 / EasyEDA 窗口
    windows = raw.get("windows") if isinstance(raw.get("windows"), list) else []
    connector_check = by_name.get("connector") or {}
    connector_ok = bool(windows) and connector_check.get("status") != "fail"
    result["connector"].update({
        "connected": connector_ok,
        "windows": len(windows),
        "detail": connector_check.get("detail") or "",
        "fix": connector_check.get("fix") or "",
    })
    if not connector_ok:
        fixes = [connector_check.get("fix") or _FIX_CONNECTOR]
        if payload.get("rejectedOrigins"):
            fixes.append("连接器来源（Origin）被拒：核对来源后设置环境变量 EASYEDA_CONNECTOR_ORIGINS=<来源> 并重启 daemon")
        return _not_ready(result, "EasyEDA Pro 未打开或连接器未连接", fixes)

    # 连接器版本过旧（窗口标记 connectorVersionOk=false）：仅提示，不阻塞
    stale = [w for w in windows if isinstance(w, dict) and w.get("connectorVersionOk") is False]
    if stale or raw.get("connectorVersionOk") is False or payload.get("connectorVersionOk") is False:
        if not warnings:
            warnings.append("连接器版本与 easyeda-agent 不匹配（仅诊断，不阻塞调用）；修复：" + _FIX_STALE_CONNECTOR)

    # 5) 宿主兼容性
    hc = payload.get("hostCompatibility") if isinstance(payload.get("hostCompatibility"), dict) else {}
    verdict = str(hc.get("verdict") or "").lower()
    result["host"] = {
        "verdict": verdict,
        "baseline": str(hc.get("baseline") or ""),
        "recommended": str(hc.get("recommended") or ""),
        "detail": "",
    }
    if verdict == "block":
        rec = result["host"]["recommended"]
        result["host"]["detail"] = "宿主版本不兼容" + (f"，建议 EasyEDA {rec}" if rec else "")
        return _not_ready(result, "EasyEDA 宿主版本不兼容", [
            f"升级 EasyEDA Pro 宿主到 {rec or '推荐版本'}（或换用兼容的 easyeda-agent 版本）后再执行现场写入",
        ])

    # 工程上下文：窗口已连接但没有打开工程时，EDA 调用会失败，按未就绪给出明确修复指引
    project_check = by_name.get("project") or {}
    if project_check and str(project_check.get("status") or "").lower() not in ("", "ok"):
        project_fix = str(project_check.get("fix") or _FIX_PROJECT).strip() or _FIX_PROJECT
        result["project"] = {"open": False, "detail": str(project_check.get("detail") or ""), "fix": project_fix}
        result["warnings"] = warnings
        return _not_ready(result, "EasyEDA 已连接，但没有打开工程", [project_fix])
    result["project"] = {"open": True, "detail": str(project_check.get("detail") or ""), "fix": ""}

    # 6) 全部通过
    result["ready"] = True
    result["status"] = "ready"
    result["status_label"] = "已就绪"
    result["summary"] = f"已就绪：{version}，已连接 {len(windows)} 个 EasyEDA 窗口"
    result["warnings"] = warnings
    if verdict and verdict not in ("ok", "skipped"):
        result["host"]["detail"] = f"宿主兼容性提示：{verdict}"
    return result


class EdaEnvProbe:
    """EDA 环境探测缓存。

    - ``get(refresh=False)``：TTL 内直接返回缓存，过期或 refresh=True 时重新探测；
    - ``check()``：给执行链路用——已就绪时走缓存，未就绪时每次重新探测，
      避免用户修好环境后仍被旧缓存拦住；
    - ``refresh_async()``：服务启动时后台探测一次，不阻塞启动。
    """

    def __init__(self, executable, runner=None, ttl: float = DEFAULT_TTL, timeout: float = HEALTH_TIMEOUT):
        self._executable = executable
        self._runner = runner
        self._ttl = float(ttl)
        self._timeout = float(timeout)
        self._lock = threading.Lock()
        self._result: dict | None = None
        self._cached_at = 0.0
        self._thread: threading.Thread | None = None

    def _current_executable(self) -> str:
        exe = self._executable
        if callable(exe):
            try:
                exe = exe()
            except Exception:
                exe = ""
        return str(exe or "")

    def _probe(self) -> dict:
        exe = self._current_executable()
        try:
            res = probe_eda(exe, runner=self._runner, timeout=self._timeout)
            # 真实环境下 daemon 未运行时自动拉起一次，避免用户手动执行 easyeda daemon start
            if (
                self._runner is None
                and isinstance(res, dict)
                and not (res.get("daemon") or {}).get("running")
                and (res.get("cli") or {}).get("found")
                and _spawn_daemon(str(res.get("resolved_path") or exe))
            ):
                for _ in range(8):
                    time.sleep(0.4)
                    retry = probe_eda(exe, runner=self._runner, timeout=self._timeout)
                    if (retry.get("daemon") or {}).get("running"):
                        return retry
            return res
        except Exception as exc:  # 探测本身不能抛到接口/执行链路
            result = _empty_result(exe)
            result["cli"]["error"] = f"{type(exc).__name__}：{exc}"
            return _not_ready(result, "环境探测异常", [f"环境探测异常：{type(exc).__name__}：{exc}"])

    def get(self, refresh: bool = False) -> dict:
        if not refresh:
            cached = self._result
            if cached is not None and (time.time() - self._cached_at) < self._ttl:
                return cached
        with self._lock:
            if not refresh and self._result is not None and (time.time() - self._cached_at) < self._ttl:
                return self._result
            self._result = self._probe()
            self._cached_at = time.time()
            return self._result

    def check(self) -> dict:
        """执行链路用：已就绪走缓存；未就绪每次重新探测，环境修好后立即可用。"""
        cached = self._result
        if cached is not None and cached.get("ready") and (time.time() - self._cached_at) < self._ttl:
            return cached
        return self.get(refresh=True)

    def snapshot(self) -> dict | None:
        return self._result

    def refresh_async(self) -> None:
        """启动时后台探测，不阻塞服务启动。"""
        if self._thread is not None and self._thread.is_alive():
            return

        def _work():
            try:
                res = self.get(refresh=True)
                logging.getLogger("workbench").info("EDA 环境探测：%s", res.get("summary") or "")
            except Exception:
                pass

        thread = threading.Thread(target=_work, name="wb-eda-env-probe", daemon=True)
        self._thread = thread
        thread.start()

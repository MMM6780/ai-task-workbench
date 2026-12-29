"""桌面集成：日志初始化、单实例、错误弹窗、独立应用窗口。

把与 HTTP 接口无关的「本机桌面行为」集中在这里，server.py 只负责组装服务。
- 独立应用窗口：用本机 Edge / Chrome 的 ``--app`` 模式打开，无地址栏、无标签页；
- 找不到 Chromium 内核浏览器时退回系统默认浏览器；
- 主实例关闭窗口即退出程序（窗口进程退出后回调 on_close）。
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable

from .config import AppConfig

# Windows 单实例互斥量句柄（进程存活期间保持打开）
_SINGLE_INSTANCE_HANDLE = None
_SINGLE_INSTANCE_NAME = "Local\\AITaskWorkbenchSingleInstance"


# ---------------------------------------------------------------- 日志
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 5
LOG_LEVEL_ENV = "WORKBENCH_LOG_LEVEL"


def _log_level() -> int:
    """日志级别：环境变量 WORKBENCH_LOG_LEVEL（DEBUG/INFO/WARNING/ERROR），默认 INFO。"""
    name = (os.environ.get(LOG_LEVEL_ENV) or "INFO").strip().upper()
    return getattr(logging, name, logging.INFO)


def setup_logging(config: AppConfig) -> None:
    """日志同时写入数据目录 logs/workbench.log 与标准输出（打包后无控制台则只写文件）。

    文件日志按 2MB 轮转、保留 5 份历史；级别由环境变量 WORKBENCH_LOG_LEVEL 控制，默认 INFO。
    """
    try:
        config.log_dir.mkdir(parents=True, exist_ok=True)
        handlers: list[logging.Handler] = [
            RotatingFileHandler(
                config.log_dir / "workbench.log",
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
        ]
        if sys.stdout is not None:
            handlers.append(logging.StreamHandler(sys.stdout))
        logging.basicConfig(
            level=_log_level(),
            format="%(asctime)s %(levelname)s %(message)s",
            handlers=handlers,
            force=True,
        )
    except Exception:
        pass


# ---------------------------------------------------------------- 弹窗
def show_error(message: str) -> None:
    """启动失败时的可见提示（打包后没有控制台，用 Windows 系统弹窗）。"""
    print(message)
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "AI 任务工作台", 0x10)
        except Exception:
            pass


class Presence:
    """界面「是否正被用户看着」：前端定时上报 focused / visible，超过 ttl 视为不在。"""

    def __init__(self, ttl: float = 8.0):
        self.ttl = ttl
        self._lock = threading.Lock()
        self._at = 0.0
        self._focused = False
        self._visible = False

    def mark(self, focused: bool, visible: bool) -> None:
        with self._lock:
            self._at = time.monotonic()
            self._focused = bool(focused)
            self._visible = bool(visible)

    def attended(self) -> bool:
        """界面聚焦且可见（且心跳未过期）→ 由页面内弹窗提示，不再弹系统窗口。"""
        with self._lock:
            if time.monotonic() - self._at > self.ttl:
                return False
            return self._focused and self._visible


#: 进程级单例：API 上报、引擎推送与服务器组装都共用它
PRESENCE = Presence()


class _PopupWorker:
    """原生弹窗队列：后台线程顺序弹出，不阻塞引擎与 HTTP 处理。"""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def submit(self, title: str, message: str) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="native-popup", daemon=True)
                self._thread.start()
        self._q.put((title, message))

    def _run(self) -> None:
        while True:
            title, message = self._q.get()
            try:
                self._show(title, message)
            except Exception:
                pass

    @staticmethod
    def _show(title: str, message: str) -> None:
        title = (title or "AI 任务工作台")[:120]
        message = (message or "")[:1500]
        if os.name == "nt":
            import ctypes

            # MB_OK | MB_ICONINFORMATION | MB_SYSTEMMODAL | MB_SETFOREGROUND | MB_TOPMOST
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x40 | 0x1000 | 0x10000 | 0x40000)
        else:
            print(f"[{title}] {message}")


_POPUP_WORKER = _PopupWorker()


def notify_popup(title: str, message: str) -> None:
    """弹出一个系统级提示窗（无人看着界面时由通知中心调用）。"""
    _POPUP_WORKER.submit(title, message)


# ---------------------------------------------------------------- 单实例
def acquire_single_instance() -> bool:
    """Windows 单实例：已有实例在跑时返回 False（避免重复双击开两个服务）。"""
    global _SINGLE_INSTANCE_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_NAME)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return False
        _SINGLE_INSTANCE_HANDLE = handle
        return True
    except Exception:
        return True


# ---------------------------------------------------------------- 端口文件
def port_file(config: AppConfig) -> Path:
    """记录当前实例实际监听端口，供重复双击时找到已有窗口。"""
    return Path(config.data_dir) / "port.txt"


def open_existing_window(config: AppConfig) -> None:
    """已有实例在跑：直接打开它的地址后退出。"""
    port = config.port
    try:
        port = int(port_file(config).read_text(encoding="utf-8").strip() or port)
    except Exception:
        pass
    open_window(config, f"http://{config.host}:{port}")


# ---------------------------------------------------------------- 应用窗口
def find_app_browser() -> str | None:
    """查找本机 Chromium 内核浏览器（用于 --app 独立应用窗口模式）。"""
    if os.name != "nt":
        return None
    candidates: list[Path] = []
    for env_key in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if not base:
            continue
        candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
        candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return None


def launch_app_window(config: AppConfig, url: str):
    """以 --app 模式启动独立窗口（无地址栏、无标签页），使用专属配置目录。

    返回浏览器进程；找不到 Chromium 浏览器或启动失败时返回 None。
    """
    browser = find_app_browser()
    if not browser:
        return None
    profile_dir = Path(config.data_dir) / "app-window"
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        args = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1280,880",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        return None


def open_window(config: AppConfig, url: str, on_close: Callable[[], None] | None = None) -> None:
    """打开界面窗口：优先独立应用窗口；没有 Chromium 浏览器时退回默认浏览器。

    on_close 在窗口进程退出后回调（主实例用它实现「关窗即退出程序」）。
    """
    proc = launch_app_window(config, url)
    if proc is None:
        webbrowser.open(url)
        return
    if on_close is None:
        return

    def _watch() -> None:
        started = time.monotonic()
        try:
            proc.wait()
        except Exception:
            pass
        # 启动器进程若在 3 秒内退出，说明它把窗口交给了同配置目录的已有浏览器进程
        # （msedge 的常见行为），此时窗口仍然开着，不能当作「用户关闭窗口」。
        if time.monotonic() - started < 3.0:
            return
        try:
            on_close()
        except Exception:
            pass

    threading.Thread(target=_watch, name="app-window-watch", daemon=True).start()

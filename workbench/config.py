"""运行配置：路径解析与可调参数。

配置来源与优先级：
1. 命令行参数（``--data-dir`` / ``--host`` / ``--port``，见 ``workbench/__main__.py``）；
2. 环境变量（仅数据目录 ``WORKBENCH_DATA_DIR``）；
3. 本文件中的默认值。

数据目录与只读资源目录是分开的：
- 数据目录（``data_dir``，默认 ``%LOCALAPPDATA%\\AITaskWorkbench``）：可写，采用 v2 分层布局
  （见 ``workbench/services/layout.py``）：``config/``（layout.json、ui-state.json）、
  ``data/``（workbench.db、master.key、migrations/）、``secrets/``、``workspaces/``、
  ``teams/``、``skills/``、``plugins/``、``artifacts/``、``logs/``、``backups/``、``cache/``、
  ``runtime/``（port.txt、instance.lock、presence.json）、``app-window/``；
- 资源目录（``resource_base()``）：只读，源码运行时是项目根目录，打包后是 PyInstaller
  的解包目录，存放 ``workbench/db/schema.sql`` 与 ``workbench/ui/``。
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

#: 覆盖数据目录的环境变量名
DATA_DIR_ENV = "WORKBENCH_DATA_DIR"
#: 默认监听地址（只监听本机回环，本地服务无鉴权，不要改成 0.0.0.0）
DEFAULT_HOST = "127.0.0.1"
#: 默认端口（被占用时 server 会自动顺延）
DEFAULT_PORT = 8765
#: 打包后的默认数据目录名
APP_DIR_NAME = "AITaskWorkbench"


def _default_data_dir() -> Path:
    """默认数据目录：优先环境变量，其次固定可写目录（打包成 exe 后 cwd 不可靠）。"""
    env = os.environ.get(DATA_DIR_ENV)
    if env:
        return Path(env)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
        return Path.home() / "AppData" / "Local" / APP_DIR_NAME
    return Path.home() / ".ai-task-workbench"


def _is_frozen() -> bool:
    """是否运行在 PyInstaller 打包后的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def resource_base() -> Path:
    """只读资源（schema.sql、ui）的根目录：源码运行时是项目根，打包后是解包目录。"""
    if _is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """定位随包分发的只读资源，例如 ``resource_path("workbench", "ui")``。"""
    return resource_base().joinpath(*parts)


@dataclass
class AppConfig:
    """全局运行配置（可通过环境变量或命令行覆盖）。

    字段按用途分组；数值默认值即出厂设置，改这里会影响所有新启动的实例。
    """

    # ---- 存储 ----
    data_dir: Path = field(default_factory=_default_data_dir)  # 可写数据目录（见模块说明）

    # ---- HTTP 服务 ----
    host: str = DEFAULT_HOST               # 监听地址，只允许本机访问
    port: int = DEFAULT_PORT               # 监听端口；被占用时自动顺延

    # ---- 执行调度 ----
    sync_execution: bool = False           # True 时在调用线程内同步跑完子任务（测试/CLI demo 用）
    max_attempts: int = 3                  # 子任务最大尝试次数（含首次）
    retry_backoff_sec: float = 0.5         # 失败重试退避基数（秒），按指数增长
    execution_concurrency: int = 2         # 子任务并发度（无依赖的子任务可并行，1 表示完全串行）
    execution_timeout_sec: float = 60.0    # 单次适配器调用超时（秒）
    max_calls_per_task: int = 40           # 单个任务总调用次数上限（含重试与降级），0 表示不限

    # ---- EDA 适配器 ----
    eda_executable: str = "easyeda"        # easyeda-agent CLI 可执行文件（PATH 或绝对路径）

    # ---- 预留 ----
    default_data_dir: Path | None = None   # 未使用：保留给未来的「恢复出厂目录」功能

    # ---- 派生路径（由 data_dir 计算，不要在外部单独赋值）----
    @property
    def log_dir(self) -> Path:
        """日志目录：``<data_dir>/logs``。"""
        return Path(self.data_dir) / "logs"

    @property
    def db_path(self) -> Path:
        """SQLite 数据库：``<data_dir>/data/workbench.db``。"""
        return Path(self.data_dir) / "data" / "workbench.db"

    @property
    def vault_key_path(self) -> Path:
        """密钥保险库主密钥：``<data_dir>/data/master.key``（需与数据库一起备份/迁移）。"""
        return Path(self.data_dir) / "data" / "master.key"

    # ---- v2 分层布局路径 ----
    @property
    def config_dir(self) -> Path:
        return Path(self.data_dir) / "config"

    @property
    def layout_path(self) -> Path:
        return self.config_dir / "layout.json"

    @property
    def ui_state_path(self) -> Path:
        return self.config_dir / "ui-state.json"

    @property
    def data_subdir(self) -> Path:
        return Path(self.data_dir) / "data"

    @property
    def migrations_dir(self) -> Path:
        return self.data_subdir / "migrations"

    @property
    def secrets_dir(self) -> Path:
        return Path(self.data_dir) / "secrets"

    @property
    def workspaces_dir(self) -> Path:
        return Path(self.data_dir) / "workspaces"

    @property
    def teams_dir(self) -> Path:
        return Path(self.data_dir) / "teams"

    @property
    def skills_dir(self) -> Path:
        return Path(self.data_dir) / "skills"

    @property
    def plugins_dir(self) -> Path:
        return Path(self.data_dir) / "plugins"

    @property
    def artifacts_dir(self) -> Path:
        return Path(self.data_dir) / "artifacts"

    @property
    def backups_dir(self) -> Path:
        return Path(self.data_dir) / "backups"

    @property
    def cache_dir(self) -> Path:
        return Path(self.data_dir) / "cache"

    @property
    def runtime_dir(self) -> Path:
        return Path(self.data_dir) / "runtime"

    @property
    def port_file(self) -> Path:
        return self.runtime_dir / "port.txt"

    @property
    def app_window_dir(self) -> Path:
        return Path(self.data_dir) / "app-window"

    def ensure_dirs(self) -> None:
        """确保数据目录与 v2 目录骨架存在（启动时调用一次）。"""
        for d in (
            self.data_dir, self.config_dir, self.data_subdir, self.secrets_dir,
            self.workspaces_dir, self.teams_dir, self.skills_dir, self.plugins_dir,
            self.artifacts_dir, self.log_dir, self.log_dir / "audit", self.log_dir / "sessions",
            self.backups_dir, self.cache_dir, self.runtime_dir, self.app_window_dir,
        ):
            Path(d).mkdir(parents=True, exist_ok=True)

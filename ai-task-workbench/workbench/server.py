"""HTTP 服务（仅标准库 http.server）：REST 接口 + 内嵌静态界面 + 服务生命周期。

职责边界：
- 接口路由全部在 ``workbench/api/``（任务 / 团队与密钥 / 系统）；
- 桌面行为（日志、单实例、弹窗、独立应用窗口）在 ``workbench/desktop.py``；
- 本文件只做三件事：把 Router 接到 BaseHTTPRequestHandler、绑定端口、启动与关闭服务。

安全：默认只监听 127.0.0.1；本地无鉴权，故不绑定 0.0.0.0。
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from .api import ApiError, FileResponse, Router, build_router
from .config import AppConfig, resource_path
from . import desktop
from .desktop import (
    acquire_single_instance,
    open_existing_window,
    open_window,
    port_file,
    setup_logging,
    show_error,
)
from .services.engine import Workbench
from .services import security

STATIC_DIR = resource_path("workbench", "ui")

#: 端口被占时最多顺延尝试的次数（8765 → 8784）
PORT_TRIES = 20


def _request_token(headers: dict[str, str], query: dict[str, str]) -> str:
    """从请求头 / Cookie / 查询参数里取访问令牌。"""
    tok = (headers.get("x-auth-token") or "").strip()
    if tok:
        return tok
    cookie = headers.get("cookie") or ""
    for part in cookie.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "wb_token":
            return value.strip()
    return (query.get("token") or "").strip()


def make_handler(wb: Workbench, router: Router | None = None):
    """生成 HTTP 请求处理类。

    router 省略时按 wb 现建一份（此时 /api/shutdown 只返回响应、不关闭服务；
    正常启动路径由 create_server 注入带关闭回调的 router）。
    """
    router = router or build_router(wb)

    class Handler(BaseHTTPRequestHandler):
        server_version = f"AITaskWorkbench/{__version__}"

        def log_message(self, fmt, *args):  # 安静模式：请求日志不刷屏
            return

        # ---------- 响应工具 ----------
        def _json(self, data, status: int = 200, extra_headers: dict[str, str] | None = None):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _error(self, message: str, status: int = 400):
            self._json({"ok": False, "error": message}, status)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype in ("application/zip", "application/octet-stream"):
                raw = self.rfile.read(min(length, 100_000_000))
                return {"__raw__": raw}
            raw = self.rfile.read(min(length, 2_000_000))
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except ValueError:
                return {}

        def _static(self, rel: str):
            path = (STATIC_DIR / rel).resolve()
            if not str(path).startswith(str(STATIC_DIR.resolve())) or not path.exists() or path.is_dir():
                return self._json({"ok": False, "error": "not found"}, 404)
            data = path.read_bytes()
            ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            charset = "; charset=utf-8" if ctype.startswith("text/") or ctype == "application/javascript" else ""
            self.send_response(200)
            self.send_header("Content-Type", ctype + charset)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        # ---------- 路由分发 ----------
        def _dispatch(self, method: str):
            parsed = urlparse(self.path)
            query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
            body = self._body() if method in ("POST", "PUT", "PATCH") else {}
            headers = {k.lower(): v for k, v in self.headers.items()}
            if not security.request_allowed(wb.db, parsed.path, _request_token(headers, query)):
                return self._error("需要访问口令，请先登录", 401)
            try:
                status, payload = router.dispatch(method, parsed.path, query, body, headers=headers)
            except ApiError as exc:
                return self._error(exc.message, exc.status)
            except (ValueError, LookupError) as exc:  # 业务参数/查找错误 → 400
                return self._error(str(exc), 400)
            except Exception as exc:  # 其他异常 → 500
                return self._error(f"{type(exc).__name__}：{exc}", 500)
            if isinstance(payload, FileResponse):
                self.send_response(status)
                self.send_header("Content-Type", payload.content_type)
                self.send_header("Content-Length", str(len(payload.content)))
                # HTTP 头只能是 latin-1：中文等非 ASCII 文件名用 ASCII 兜底 + RFC 5987 filename* 传真实名
                if payload.filename.isascii():
                    ascii_name = payload.filename
                else:
                    ascii_name = "".join(
                        c if (c.isascii() and c not in '"\\') else "_" for c in payload.filename
                    ).strip() or "download"
                disposition = f'attachment; filename="{ascii_name}"'
                if payload.filename_star:
                    disposition += f"; filename*=UTF-8''{quote(payload.filename_star)}"
                self.send_header("Content-Disposition", disposition)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload.content)
                return
            extra: dict[str, str] = {}
            if isinstance(payload, dict):
                tok = payload.get("token")
                if tok:
                    extra["Set-Cookie"] = (
                        f"wb_token={tok}; Path=/; HttpOnly; SameSite=Strict; Max-Age={security.SESSION_TTL_SEC}"
                    )
                elif parsed.path == "/api/auth/logout" or (
                    parsed.path == "/api/settings/security" and payload.get("enabled") is False
                ):
                    extra["Set-Cookie"] = "wb_token=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
            return self._json(payload, status, extra_headers=extra)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            return self._dispatch("GET")

        def do_POST(self):
            return self._dispatch("POST")

        def do_DELETE(self):
            return self._dispatch("DELETE")

        def do_PATCH(self):
            return self._dispatch("PATCH")

    return Handler


def create_server(config: AppConfig | None = None, wb: Workbench | None = None,
                  port_tries: int = 1) -> ThreadingHTTPServer:
    """创建 HTTP 服务。port_tries > 1 时，端口被占会自动往后找可用端口。"""
    config = config or AppConfig()
    wb = wb or Workbench(config)
    last_exc: Exception | None = None
    for port in range(config.port, config.port + max(1, port_tries)):
        server: ThreadingHTTPServer | None = None

        def _shutdown() -> None:
            if server is not None:
                server.shutdown()

        router = build_router(wb, on_shutdown=_shutdown)
        try:
            server = ThreadingHTTPServer((config.host, port), make_handler(wb, router))
        except OSError as exc:
            last_exc = exc
            continue
        config.port = port
        server.daemon_threads = True
        server.workbench = wb  # type: ignore[attr-defined]
        server.router = router  # type: ignore[attr-defined]
        return server
    raise last_exc or OSError("端口不可用")


def _data_dir_writable(path: Path) -> tuple[bool, str]:
    """启动预检：数据目录能否真正创建/写入文件（SQLite 打不开多半是这里失败）。"""
    probe = path / f".write-probe-{os.getpid()}.tmp"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, ""
    except OSError as exc:
        return False, f"{type(exc).__name__}：{exc}"


def _desktop_sink(note: dict) -> None:
    """通知中心的桌面弹窗回调：界面正被用户看着时由页面内弹窗提示，否则弹系统窗口。"""
    if desktop.PRESENCE.attended():
        return
    desktop.notify_popup(note.get("title") or "AI 任务工作台", note.get("message") or "")


def run(config: AppConfig | None = None, open_browser: bool | None = None) -> None:
    """启动服务并阻塞运行。打包环境默认以独立应用窗口打开界面，关窗即退出。"""
    config = config or AppConfig()
    try:
        config.ensure_dirs()
    except Exception as exc:
        show_error(f"数据目录不可写：{config.data_dir}\n{type(exc).__name__}：{exc}")
        return
    ok, why = _data_dir_writable(Path(config.data_dir))
    if not ok:
        app_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()
        show_error(
            f"数据目录不可写：{config.data_dir}\n{why}\n\n"
            "常见原因：程序所在目录带有「低完整性标签（Low Mandatory Level）」（例如从低完整性位置复制而来），"
            "系统会把从该目录启动的程序也降到低完整性，从而无权写入用户数据目录。\n\n"
            "修复：在 PowerShell 执行一次（把程序目录整体设为 Medium 完整性级别）：\n"
            f'icacls "{app_dir}" /setintegritylevel "(OI)(CI)Medium" /T /C\n'
            "然后重新启动程序。"
        )
        return
    setup_logging(config)
    log = logging.getLogger("workbench")
    if open_browser is None:
        open_browser = bool(getattr(sys, "frozen", False))
    if not acquire_single_instance():
        open_existing_window(config)
        return
    try:
        server = create_server(config, port_tries=PORT_TRIES)
    except Exception as exc:
        log.exception("服务启动失败")
        hint = ""
        if "unable to open database" in str(exc).lower():
            hint = (
                "\n提示：数据库文件打不开，多为数据目录不可写（检查目录权限/完整性标签，"
                "程序目录被标为 Low Mandatory Level 时需设为 Medium）。"
            )
        show_error(
            f"服务启动失败：{type(exc).__name__}：{exc}\n"
            f"可能端口 {config.port}~{config.port + PORT_TRIES - 1} 都被占用，或数据目录不可写。{hint}"
        )
        return
    server.workbench.notifier.add_sink(_desktop_sink)
    # 启动时后台探测 EDA 环境（CLI / daemon / 连接器），不阻塞服务启动
    server.workbench.eda_env.refresh_async()
    url = f"http://{config.host}:{config.port}"
    try:
        port_file(config).write_text(str(config.port), encoding="utf-8")
    except Exception:
        pass
    print(f"AI 任务工作台已启动：{url}")
    print(f"数据目录：{config.data_dir}")
    log.info("服务已启动：%s，数据目录：%s", url, config.data_dir)
    if open_browser:
        threading.Timer(0.8, lambda: open_window(config, url, on_close=server.shutdown)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭…")
    finally:
        server.server_close()
        log.info("服务已关闭")

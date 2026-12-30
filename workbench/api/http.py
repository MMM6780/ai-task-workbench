"""接口层基础设施：路由匹配、请求上下文与统一响应。

设计目标：不引入第三方框架，仅用标准库实现可读的 REST 路由表。
- 路径参数写成 ``{name}``，例如 ``/api/tasks/{task_id}/approve``；
- 路由按「方法 + 路径」精确匹配；
- 处理函数返回 ``dict`` 时自动包装为 HTTP 200 JSON；需要其他状态码时返回 ``Response``；
- 业务错误抛 ``ApiError``，由 server 统一转成 ``{"ok": false, "error": ...}``。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Request:
    """一次接口调用：路径参数、查询参数与 JSON 请求体。"""

    method: str
    path: str
    params: dict[str, str] = field(default_factory=dict)
    query: dict[str, str] = field(default_factory=dict)
    body: dict = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Response:
    """非 200 响应（例如 201 Created）用这个包装。"""

    status: int
    data: Any


@dataclass
class FileResponse:
    """二进制下载响应（例如备份导出 zip）：server 直接写出字节并附带下载头。"""

    filename: str
    content: bytes
    content_type: str = "application/octet-stream"
    filename_star: str | None = None


class ApiError(Exception):
    """接口层业务错误：message 直接返回给前端，status 为 HTTP 状态码。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


Handler = Callable[[Request], Any]

_PARAM_RE = re.compile(r"\{(\w+)\}")


class Router:
    """极简路由表：支持 {name} 路径参数。"""

    def __init__(self) -> None:
        self._routes: list[tuple[str, re.Pattern[str], tuple[str, ...], Handler]] = []
        self._declared: list[tuple[str, str]] = []

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        """注册一条路由。pattern 中的 {name} 会匹配单个路径段。"""
        names = tuple(_PARAM_RE.findall(pattern))
        regex = "^" + _PARAM_RE.sub(r"([^/]+)", pattern) + "$"
        self._routes.append((method.upper(), re.compile(regex), names, handler))
        self._declared.append((method.upper(), pattern))

    # 常用方法的简写
    def get(self, pattern: str, handler: Handler) -> None:
        self.add("GET", pattern, handler)

    def post(self, pattern: str, handler: Handler) -> None:
        self.add("POST", pattern, handler)

    def patch(self, pattern: str, handler: Handler) -> None:
        self.add("PATCH", pattern, handler)

    def delete(self, pattern: str, handler: Handler) -> None:
        self.add("DELETE", pattern, handler)

    def dispatch(self, method: str, path: str, query: dict[str, str] | None = None,
                 body: dict | None = None, headers: dict[str, str] | None = None) -> tuple[int, Any]:
        """按「方法 + 路径」找到处理函数并执行，返回 (HTTP 状态码, 响应数据)。"""
        method = method.upper()
        hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        for route_method, regex, names, handler in self._routes:
            if route_method != method:
                continue
            match = regex.match(path)
            if not match:
                continue
            req = Request(
                method=method,
                path=path,
                params=dict(zip(names, match.groups())),
                query=dict(query or {}),
                body=dict(body or {}),
                headers=hdrs,
            )
            result = handler(req)
            if isinstance(result, Response):
                return result.status, result.data
            return 200, result
        raise ApiError("not found", 404)

    def routes(self) -> list[tuple[str, str]]:
        """返回已注册的 (方法, 路径模板) 列表，按注册顺序。"""
        return list(self._declared)

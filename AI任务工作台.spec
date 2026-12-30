# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：AI 任务工作台（onedir 模式）。

构建（在 ai-task-workbench 目录下）：
    python -m PyInstaller --noconfirm --clean AI任务工作台.spec

支持 --distpath / --workpath 参数。本项目产物统一放在工作区根目录（与 ai-task-workbench 同级）：
    python -m PyInstaller --noconfirm --clean ^
        --distpath ".." --workpath "build" "AI任务工作台.spec"

hiddenimports 需与 workbench 子包保持同步：新增模块时在下方补一行。
"""
from PyInstaller.utils.hooks import collect_all

datas = [
    ("workbench/ui", "workbench/ui"),
    ("workbench/db/schema.sql", "workbench/db"),
    ("workbench/db/migrations", "workbench/db/migrations"),
    ("workbench/data", "workbench/data"),
]

# cryptography 带 Rust/DLL 扩展，交给官方 hooks 全量收集最稳妥
crypto_datas, crypto_binaries, crypto_hidden = collect_all("cryptography")

a = Analysis(
    ["app_main.py"],
    pathex=["."],
    binaries=crypto_binaries,
    datas=datas + crypto_datas,
    hiddenimports=crypto_hidden + [
        "workbench",
        "workbench.server",
        "workbench.desktop",
        "workbench.api",
        "workbench.api.http",
        "workbench.api.tasks",
        "workbench.api.catalog",
        "workbench.api.system",
        "workbench.api.notifications",
        "workbench.api.backup",
        "workbench.api.usage",
        "workbench.api.router",
        "workbench.api.security",
        "workbench.api.workspaces",
        "workbench.api.skills",
        "workbench.services.engine",
        "workbench.services.eda_env",
        "workbench.services.cases",
        "workbench.services.delivery",
        "workbench.services.notify",
        "workbench.services.backup",
        "workbench.services.usage",
        "workbench.services.keypool",
        "workbench.services.audit",
        "workbench.services.seed",
        "workbench.services.security",
        "workbench.services.version_check",
        "workbench.services.layout",
        "workbench.services.team_files",
        "workbench.services.skills",
        "workbench.adapters.registry",
        "workbench.adapters.builtin",
        "workbench.adapters.llm",
        "workbench.adapters.eda",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tests", "tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AI任务工作台",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="workbench/ui/icon.ico",
    version="version_info.txt",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AI任务工作台",
)

@echo off
chcp 65001 >nul
title AI 任务工作台
cd /d "%~dp0"
echo 正在启动 AI 任务工作台...
echo.
python -m workbench serve
if errorlevel 1 (
  echo.
  echo 启动失败：请确认已安装 Python 3.11 及以上版本，并在本目录执行过 pip install -e .
  pause
)

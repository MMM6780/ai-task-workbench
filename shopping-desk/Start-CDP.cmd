@echo off
setlocal
if exist "%LOCALAPPDATA%\ShoppingDesk\Tools\node_modules\playwright" set "NODE_PATH=%LOCALAPPDATA%\ShoppingDesk\Tools\node_modules;%NODE_PATH%"
where.exe node.exe >nul 2>nul
if errorlevel 1 (
  echo Node.js is required. See CDP.md for setup.
  pause
  exit /b 1
)
if not exist "%~dp0cdp.cjs" (
  echo Please extract the entire shopping desk ZIP before starting.
  pause
  exit /b 1
)
node.exe "%~dp0cdp.cjs" %1
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%

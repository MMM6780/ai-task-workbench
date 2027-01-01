@echo off
setlocal
set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" goto problem
if not exist "%~dp0manifest.json" goto problem
if not exist "%~dp0index.html" goto problem
for %%I in ("%~dp0.") do set "DESK=%%~fI"
start "" "%EDGE%" --user-data-dir="%LOCALAPPDATA%\ShoppingDesk\Edge" --no-first-run --no-default-browser-check --load-extension="%DESK%" --new-window "%~dp0open.html"
exit /b 0
:problem
echo Please extract the whole ZIP, then open README.md for setup.
pause
exit /b 1

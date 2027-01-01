@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "CHECK=0"
if /i "%~1"=="--self-test" set "CHECK=1"
if not "%~1"=="" if "%CHECK%"=="0" exit /b 2
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" goto compiler
if not exist "%~dp0Hover.cs" goto source
if not exist "%~dp0Topic.cs" goto source
set "TARGET=%~dp0Hover.exe"
"%CSC%" /nologo /target:winexe /platform:anycpu /codepage:65001 /optimize+ /debug- /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:"%TARGET%" "%~dp0Hover.cs" "%~dp0Topic.cs"
if errorlevel 1 goto failed
start "" /wait "%TARGET%" --self-test
if errorlevel 1 goto failed
if "%CHECK%"=="1" (
  echo Self-test passed.
  exit /b 0
)
start "" "%TARGET%"
if errorlevel 1 goto failed
exit /b 0
:compiler
echo Windows .NET Framework 4.x compiler not found. See README.md.
goto problem
:source
echo Extract the complete ZIP first.
goto problem
:failed
echo Build, self-test or launch failed. Exit any previous instance and check README.md.
:problem
if "%CHECK%"=="0" pause
exit /b 1

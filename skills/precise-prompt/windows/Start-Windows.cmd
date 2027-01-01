@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "TEST=0"
if /i "%~1"=="--self-test" set "TEST=1"
if not "%~1"=="" if "%TEST%"=="0" exit /b 2
pushd "%~dp0"
set "W=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
set "CSC=%W%\csc.exe"
set "R=/r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /r:System.Xaml.dll /r:%W%\WPF\PresentationCore.dll /r:%W%\WPF\PresentationFramework.dll /r:%W%\WPF\WindowsBase.dll /r:%W%\WPF\UIAutomationClient.dll /r:%W%\WPF\UIAutomationTypes.dll /r:%W%\WPF\UIAutomationProvider.dll"
set "FLAGS=/nologo /platform:x64 /optimize+ /debug- /codepage:65001 /resource:Panel.xaml,Panel.xaml /resource:Dock.xaml,Dock.xaml"
if not exist "%CSC%" goto failed
if not exist "translation.schema.json" goto failed
if not exist "bin" mkdir "bin"
"%CSC%" %FLAGS% %R% /target:exe /out:bin\Check.exe Program.cs Panel.cs Editor.cs Translator.cs
if errorlevel 1 goto failed
bin\Check.exe --self-test
if errorlevel 1 goto failed
bin\Check.exe --make-icon bin\Prompt.ico
if errorlevel 1 goto failed
"%CSC%" %FLAGS% %R% /target:winexe /win32icon:bin\Prompt.ico /out:bin\PrecisePrompt.exe Program.cs Panel.cs Editor.cs Translator.cs
if errorlevel 1 goto failed
copy /y "translation.schema.json" "bin\translation.schema.json" >nul
if errorlevel 1 goto failed
copy /y "*.txt" "bin\" >nul
if errorlevel 1 goto failed
start "" /wait "bin\PrecisePrompt.exe" --self-test
if errorlevel 1 goto failed
if "%TEST%"=="1" (
  echo Self-test passed.
  popd
  exit /b 0
)
set "SKILLS=%USERPROFILE%\.codex\skills"
if defined CODEX_HOME set "SKILLS=%CODEX_HOME%\skills"
if exist "%SKILLS%\precise-prompt\SKILL.md" goto launch
if exist "%SKILLS%\precise-prompt" goto failed
set "SRC=.\skill"
if not exist "%SRC%\SKILL.md" set "SRC=.."
if not exist "%SRC%\SKILL.md" goto failed
mkdir "%SKILLS%\precise-prompt"
if errorlevel 1 goto failed
for %%F in (agents references scripts) do (
  "%SystemRoot%\System32\xcopy.exe" "%SRC%\%%F" "%SKILLS%\precise-prompt\%%F\" /I /E /Q >nul
  if errorlevel 1 goto failed
)
copy /y "%SRC%\SKILL.md" "%SKILLS%\precise-prompt\SKILL.md" >nul
if errorlevel 1 goto failed
:launch
start "" "bin\PrecisePrompt.exe"
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Setup failed. Exit any previous instance, verify the extracted files and see README.md.
popd
if "%TEST%"=="0" pause
exit /b 1

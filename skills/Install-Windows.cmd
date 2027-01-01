@echo off
setlocal
set "SHOP_SOURCE=%~dp0"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $src=$env:SHOP_SOURCE; $base=if($env:CODEX_HOME){$env:CODEX_HOME}else{Join-Path $HOME '.codex'}; $root=Join-Path $base 'skills'; $names='product-selector','xianyu-scout','shopping-cart','skill-platform-builder','skill-review','precise-prompt','chat-ime'; foreach($name in $names){if(!(Test-Path -LiteralPath (Join-Path $src ($name+'/SKILL.md')) -PathType Leaf)){throw 'Please extract the entire ZIP first.'}}; [IO.Directory]::CreateDirectory($root) | Out-Null; foreach($name in $names){$dest=Join-Path $root $name; if(Test-Path -LiteralPath $dest){Write-Host ('Skipped existing: '+$dest); continue}; $folder=New-Item -Path $dest -ItemType Directory; Get-ChildItem -LiteralPath (Join-Path $src $name) | Where-Object { $_.Name -ne 'windows' } | ForEach-Object {Copy-Item -LiteralPath $_.FullName -Destination $folder.FullName -Recurse}; Write-Host ('Installed: '+$folder.FullName)}; Write-Host 'Restart Codex to load new skills.'"
set "result=%errorlevel%"
if not "%result%"=="0" echo Installation failed. See the error above.
if /i not "%~1"=="--no-pause" pause
exit /b %result%

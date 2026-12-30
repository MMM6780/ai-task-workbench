<#
.SYNOPSIS
    一键发布 AI 任务工作台（Phase 4 / v1.0）：同步版本号 → 构建（测试 + exe + 冒烟）→ 发布包（便携 zip + SHA256 + 文档）→（可选）Inno Setup 安装包。

.DESCRIPTION
    版本号唯一来源：workbench/__init__.py 的 __version__。
    发布产物输出到 ai-task-workbench\release\v<版本号>\：
      AI任务工作台-v<版本号>-win64.zip   便携版（解压即用，含整个 onedir 目录）
      SHA256SUMS.txt                      校验和（exe 与 zip）
      README.md / CHANGELOG.md / 用户手册.md / 管理员手册.md
    加 -BuildInstaller 时，若本机有 ISCC.exe（Inno Setup 6+），额外生成
    release\installer\AI任务工作台-Setup-<版本号>.exe。

.PARAMETER SkipTests
    跳过单元测试（仅本地快速出包时使用，正式发布不要跳过）。

.PARAMETER SkipBuild
    不重新构建，直接使用已有的 ..\AI任务工作台 产物打发布包。

.PARAMETER BuildInstaller
    额外编译 Inno Setup 安装包（需要本机安装 Inno Setup 6+）。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\release.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$SkipBuild,
    [switch]$BuildInstaller
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DistPath = Split-Path -Parent $ProjectRoot
$AppName = "AI任务工作台"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==== $Text ====" -ForegroundColor Cyan
}

Push-Location $ProjectRoot
try {
    # 1) 读取唯一版本号来源
    Write-Step "读取版本号"
    $initText = Get-Content -Path (Join-Path $ProjectRoot "workbench\__init__.py") -Raw -Encoding UTF8
    if ($initText -notmatch '__version__\s*=\s*"([^"]+)"') {
        throw "无法从 workbench/__init__.py 读取 __version__"
    }
    $Version = $Matches[1]
    if ($Version -notmatch '^\d+\.\d+\.\d+$') {
        throw "版本号格式不是 x.y.z：$Version"
    }
    Write-Host "版本：$Version"

    # 同步 installer.iss 的 MyAppVersion
    $issPath = Join-Path $PSScriptRoot "installer.iss"
    if (Test-Path -LiteralPath $issPath) {
        $issText = Get-Content -Path $issPath -Raw -Encoding UTF8
        $issNew = [regex]::Replace($issText, '#define MyAppVersion "[^"]*"', "#define MyAppVersion `"$Version`"")
        if ($issNew -ne $issText) {
            [System.IO.File]::WriteAllText($issPath, $issNew, (New-Object System.Text.UTF8Encoding($false)))
            Write-Host "已同步 installer.iss 版本为 $Version"
        }
    }

    # 2) 构建（测试 + PyInstaller + 冒烟）
    if (-not $SkipBuild) {
        Write-Step "调用 build.ps1 构建"
        $buildArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "build.ps1"))
        if ($SkipTests) { $buildArgs += "-SkipTests" }
        & powershell @buildArgs
        if ($LASTEXITCODE -ne 0) { throw "build.ps1 失败（退出码 $LASTEXITCODE）" }
    } else {
        Write-Host "已跳过构建，使用现有产物" -ForegroundColor Yellow
    }

    $appDir = Join-Path $DistPath $AppName
    $exePath = Join-Path $appDir "$AppName.exe"
    if (-not (Test-Path -LiteralPath $exePath)) {
        throw "未找到构建产物：$exePath（请先运行 scripts\build.ps1）"
    }

    # 3) 组装发布目录
    Write-Step "生成发布包"
    $outDir = Join-Path $ProjectRoot "release\v$Version"
    if (Test-Path -LiteralPath $outDir) {
        Remove-Item -LiteralPath $outDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null

    foreach ($doc in @("README.md", "CHANGELOG.md", "用户手册.md", "管理员手册.md")) {
        $p = Join-Path $ProjectRoot $doc
        if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $outDir }
        else { Write-Host "缺少文档：$doc（已跳过）" -ForegroundColor Yellow }
    }

    $zipName = "$AppName-v$Version-win64.zip"
    $zipPath = Join-Path $outDir $zipName
    Compress-Archive -Path $appDir -DestinationPath $zipPath -CompressionLevel Optimal
    $zipInfo = Get-Item -LiteralPath $zipPath
    Write-Host "便携版：$zipPath（$([math]::Round($zipInfo.Length / 1MB, 2)) MB）"

    $exeHash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash.ToLower()
    $zipHash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLower()
    $sums = @(
        "$exeHash  $AppName/$AppName.exe",
        "$zipHash  $zipName"
    ) -join "`r`n"
    [System.IO.File]::WriteAllText((Join-Path $outDir "SHA256SUMS.txt"), $sums + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "校验和：$($outDir)\SHA256SUMS.txt"

    # 4) 可选：Inno Setup 安装包
    if ($BuildInstaller) {
        Write-Step "编译 Inno Setup 安装包"
        $iscc = $null
        $candidates = @(
            (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
        )
        foreach ($c in $candidates) { if ($c -and (Test-Path -LiteralPath $c)) { $iscc = $c; break } }
        if (-not $iscc) {
            $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
            if ($cmd) { $iscc = $cmd.Source }
        }
        if (-not $iscc) {
            Write-Host "未找到 ISCC.exe（Inno Setup 6+）。已跳过安装包编译；可安装 Inno Setup 后执行：" -ForegroundColor Yellow
            Write-Host "  ISCC.exe scripts\installer.iss"
        } else {
            & $iscc (Join-Path $PSScriptRoot "installer.iss")
            if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败（退出码 $LASTEXITCODE）" }
            Write-Host "安装包已生成：$($ProjectRoot)\release\installer" -ForegroundColor Green
        }
    } else {
        Write-Host "未请求安装包（加 -BuildInstaller 可生成）" -ForegroundColor Yellow
    }

    Write-Host ""
    Write-Host "发布完成：$Version -> $outDir" -ForegroundColor Green
}
finally {
    Pop-Location
}

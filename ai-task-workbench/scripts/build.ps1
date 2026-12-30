<#
.SYNOPSIS
    一键构建 AI 任务工作台（Phase 0.5）：同步版本号 → 跑测试 → PyInstaller → 完整性级别 → 真实 exe 冒烟。

.DESCRIPTION
    版本号唯一来源：workbench/__init__.py 的 __version__。
    构建产物输出到工作区根目录（ai-task-workbench 的上一级）的「AI任务工作台」目录。

.PARAMETER SkipTests
    跳过单元测试（仅本地快速打包时使用，正式发布不要跳过）。

.PARAMETER DistPath
    产物输出目录，默认 ai-task-workbench 的上一级目录。

.PARAMETER SkipIntegrity
    跳过 icacls 设置 Medium 完整性级别（非 Windows 或受限环境）。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\build.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [string]$DistPath = "",
    [switch]$SkipIntegrity
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if (-not $DistPath) { $DistPath = Split-Path -Parent $ProjectRoot }
$SpecName = "AI任务工作台.spec"
$AppName = "AI任务工作台"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==== $Text ====" -ForegroundColor Cyan
}

function Invoke-Checked([string]$Label, [scriptblock]$Action) {
    & $Action
    if ($LASTEXITCODE -ne 0) {
        throw "$Label 失败（退出码 $LASTEXITCODE）"
    }
}

Push-Location $ProjectRoot
try {
    # 1) 读取唯一版本号来源
    Write-Step "读取版本号"
    $initPath = Join-Path $ProjectRoot "workbench\__init__.py"
    $initText = Get-Content -Path $initPath -Raw -Encoding UTF8
    if ($initText -notmatch '__version__\s*=\s*"([^"]+)"') {
        throw "无法从 workbench/__init__.py 读取 __version__"
    }
    $Version = $Matches[1]
    if ($Version -notmatch '^(\d+)\.(\d+)\.(\d+)$') {
        throw "版本号格式不是 x.y.z：$Version"
    }
    $VerTuple = "$($Matches[1]), $($Matches[2]), $($Matches[3]), 0"
    Write-Host "版本：$Version"

    # 2) 同步 version_info.txt（保证 exe 文件属性与 __version__ 一致）
    Write-Step "同步 version_info.txt"
    $viPath = Join-Path $ProjectRoot "version_info.txt"
    $viText = Get-Content -Path $viPath -Raw -Encoding UTF8
    $viNew = $viText
    $viNew = [regex]::Replace($viNew, 'filevers=\([^)]*\)', "filevers=($VerTuple)")
    $viNew = [regex]::Replace($viNew, 'prodvers=\([^)]*\)', "prodvers=($VerTuple)")
    $viNew = [regex]::Replace($viNew, 'StringStruct\("FileVersion",\s*"[^"]*"\)', "StringStruct(`"FileVersion`", `"$Version`")")
    $viNew = [regex]::Replace($viNew, 'StringStruct\("ProductVersion",\s*"[^"]*"\)', "StringStruct(`"ProductVersion`", `"$Version`")")
    if ($viNew -ne $viText) {
        [System.IO.File]::WriteAllText($viPath, $viNew, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "已更新 version_info.txt 为 $Version"
    } else {
        Write-Host "version_info.txt 已是最新"
    }

    # 3) 单元测试
    if (-not $SkipTests) {
        Write-Step "运行单元测试"
        $env:PYTHONIOENCODING = "utf-8"
        Invoke-Checked "单元测试" { python -m unittest discover -s tests }
    } else {
        Write-Host "已跳过单元测试" -ForegroundColor Yellow
    }

    # 4) PyInstaller 打包
    Write-Step "PyInstaller 打包（onedir）"
    $buildDir = Join-Path $ProjectRoot "build"
    Invoke-Checked "PyInstaller 打包" {
        python -m PyInstaller --noconfirm --clean --distpath $DistPath --workpath $buildDir $SpecName
    }
    $appDir = Join-Path $DistPath $AppName
    $exePath = Join-Path $appDir "$AppName.exe"
    if (-not (Test-Path -LiteralPath $exePath)) {
        throw "未找到构建产物：$exePath"
    }
    Write-Host "产物：$appDir"

    # 5) 完整性级别 Medium：产物目录会继承父目录的标签（父目录是 Low 时，
    #    从 exe 启动的进程也会被降到低完整性，写不了 %LOCALAPPDATA% 数据目录，
    #    表现为启动弹「unable to open database file」）。直接调用 Win32 API 设置，
    #    不依赖 icacls（部分受限环境里 icacls 不可用），子文件自动继承。
    if (-not $SkipIntegrity -and $env:OS -eq "Windows_NT") {
        Write-Step "设置目录完整性级别 Medium"
        $labelCode = @'
using System;
using System.Runtime.InteropServices;
public static class WorkbenchIntegrity {
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern uint SetNamedSecurityInfoW(string pObjectName, int ObjectType, uint SecurityInfo, IntPtr psidOwner, IntPtr psidGroup, IntPtr pDacl, IntPtr pSacl);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool ConvertStringSecurityDescriptorToSecurityDescriptorW(string sddl, uint rev, out IntPtr sd, out uint len);
    [DllImport("advapi32.dll", SetLastError=true)]
    static extern bool GetSecurityDescriptorSacl(IntPtr sd, out bool present, out IntPtr sacl, out bool defaulted);
    [DllImport("kernel32.dll")]
    static extern IntPtr LocalFree(IntPtr h);
    public static uint SetMedium(string path) {
        IntPtr sd; uint len;
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW("S:(ML;OICI;NW;;;ME)", 1, out sd, out len)) return 0xFFFFFFFF;
        IntPtr sacl; bool present; bool def;
        GetSecurityDescriptorSacl(sd, out present, out sacl, out def);
        uint rc = SetNamedSecurityInfoW(path, 1, 0x10, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, sacl);
        LocalFree(sd);
        return rc;
    }
}
'@
        if (-not ("WorkbenchIntegrity" -as [type])) {
            Add-Type -TypeDefinition $labelCode -Language CSharp
        }
        $rc = [WorkbenchIntegrity]::SetMedium($appDir)
        if ($rc -ne 0) { throw "设置完整性级别失败（Win32 错误 $rc）" }
        Write-Host "已将 $appDir 设为 Medium 完整性级别（子文件自动继承）" -ForegroundColor Green
    } else {
        Write-Host "已跳过完整性级别设置" -ForegroundColor Yellow
    }

    # 6) 真实 exe 冒烟：独立临时数据目录 + 随机空闲端口，不碰用户数据、不弹浏览器
    Write-Step "冒烟测试（真实 exe）"
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    $smokeData = Join-Path ([System.IO.Path]::GetTempPath()) ("wb_smoke_" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Path $smokeData -Force | Out-Null
    $proc = $null
    try {
        $proc = Start-Process -FilePath $exePath -ArgumentList @("--data-dir", $smokeData, "--port", "$port", "--no-browser") -PassThru
        $base = "http://127.0.0.1:$port"
        $health = $null
        for ($i = 0; $i -lt 60; $i++) {
            if ($proc.HasExited) { throw "exe 提前退出（退出码 $($proc.ExitCode)）" }
            try {
                $health = Invoke-RestMethod -Uri "$base/api/health" -TimeoutSec 2
                if ($health -and $health.ok) { break }
            } catch {
                Start-Sleep -Milliseconds 500
            }
        }
        if (-not ($health -and $health.ok)) { throw "冒烟失败：/api/health 未就绪" }
        if ($health.version -ne $Version) {
            throw "冒烟失败：/api/health 版本 $($health.version) 与 $Version 不一致"
        }
        # 备份导出接口可用（返回 zip 字节）
        $backupTmp = Join-Path $smokeData "smoke-backup.zip"
        Invoke-WebRequest -Uri "$base/api/backup/export" -OutFile $backupTmp -TimeoutSec 10 -UseBasicParsing | Out-Null
        $bytes = [System.IO.File]::ReadAllBytes($backupTmp)
        if ($bytes.Length -lt 4 -or $bytes[0] -ne 0x50 -or $bytes[1] -ne 0x4B) {
            throw "冒烟失败：备份导出不是 zip"
        }
        Write-Host "冒烟通过：health ok，版本 $($health.version)，备份导出 $($bytes.Length) 字节" -ForegroundColor Green
    }
    finally {
        if ($proc -and -not $proc.HasExited) {
            & taskkill /PID $proc.Id /T /F 2>$null | Out-Null
        }
        Remove-Item -LiteralPath $smokeData -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Host ""
    Write-Host "构建完成：$Version -> $exePath" -ForegroundColor Green
}
finally {
    Pop-Location
}

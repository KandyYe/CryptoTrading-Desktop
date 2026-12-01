<#
.SYNOPSIS
  CryptoTrading Windows 一键打包：建虚拟环境 → 装依赖 → 打包 → 冒烟测试 → 压缩 zip。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1                # Nuitka 打包
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Tool nuitka -Console
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Python "py -3.11"
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -NoBuiltinStrategies   # 精简版：不含内置策略
#>
param(
    [ValidateSet("all", "nuitka")] [string]$Tool = "nuitka",
    [string]$Python = "py -3.11",      # 没装 py 启动器就写完整路径，如 C:\Python311\python.exe
    [switch]$Console,                  # 打带控制台窗口的调试版
    [switch]$SkipInstall,              # 已装好依赖时跳过 pip
    [switch]$SkipSmoke,                # 跳过冒烟测试
    [switch]$NoZip,
    [switch]$NewVenv,                  # 忽略已激活的虚拟环境，强制使用 .venv-build
    [switch]$NoBuiltinStrategies,      # 不打包内置策略（精简版，zip 名带 -lite）
    [int]$SmokeSeconds = 20
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Venv = Join-Path $Root ".venv-build"
# 已激活虚拟环境（如 .venv）时直接用它；否则建 .venv-build
if ($env:VIRTUAL_ENV -and -not $NewVenv -and (Test-Path (Join-Path $env:VIRTUAL_ENV "Scripts\python.exe"))) {
    $Venv = $env:VIRTUAL_ENV
    Write-Host "使用已激活的虚拟环境：$Venv" -ForegroundColor Yellow
}
$Py = Join-Path $Venv "Scripts\python.exe"
$Release = Join-Path $Root "dist-release"
$Version = (Select-String -Path "cryptotrading\__init__.py" -Pattern '__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
$Results = @()

function Step($msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }

# 1. 虚拟环境
if (-not (Test-Path $Py)) {
    Step "创建虚拟环境 $Venv（$Python）"
    $parts = @($Python -split " " | Where-Object { $_ })
    $pyArgs = @(); if ($parts.Count -gt 1) { $pyArgs = $parts[1..($parts.Count - 1)] }
    & $parts[0] @pyArgs -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败，请确认已安装 64 位 Python 3.11/3.12，或用 -Python 指定路径" }
}
& $Py -c "import sys; print(sys.version)"

# 2. 依赖
if (-not $SkipInstall) {
    Step "安装依赖"
    & $Py -m pip install --upgrade pip wheel | Out-Host
    & $Py -m pip install -r requirements.txt -r packaging\requirements-build.txt | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "pip 安装失败" }
}

# 3. 打包 + 冒烟 + 压缩
function Invoke-Smoke($exe) {
    if ($SkipSmoke) { return "跳过" }
    $home_ = Join-Path $env:TEMP ("ct_smoke_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force $home_ | Out-Null
    $env:CRYPTOTRADING_HOME = $home_          # 冒烟用临时数据目录，不污染产物目录
    try {
        $p = Start-Process -FilePath $exe -ArgumentList "--smoke", $SmokeSeconds -PassThru
        if (-not $p.WaitForExit(($SmokeSeconds + 60) * 1000)) { $p.Kill(); return "失败：超时未退出" }
        $crash = Join-Path $home_ "logs\crash.log"
        if (Test-Path $crash) {
            Write-Host (Get-Content $crash -Raw) -ForegroundColor Red
            return "失败：有 crash.log（$crash）"
        }
        if ($p.ExitCode -ne 0) { return "失败：退出码 $($p.ExitCode)，日志目录 $home_\logs" }
        return "通过"
    } finally {
        Remove-Item Env:\CRYPTOTRADING_HOME -ErrorAction SilentlyContinue
    }
}

function Pack($name, $script, $distDir) {
    Step "打包：$name"
    $args_ = @("packaging\$script")
    if ($Console) { $args_ += "--console" }
    if ($NoBuiltinStrategies) { $args_ += "--no-builtin-strategies" }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & $Py @args_ | Out-Host
    if ($LASTEXITCODE -ne 0) { return [pscustomobject]@{工具 = $name; 结果 = "打包失败"; 用时 = $sw.Elapsed.ToString("mm\:ss"); 产物 = "" } }
    $exe = Join-Path $distDir "CryptoTrading.exe"
    $smoke = Invoke-Smoke $exe
    $zip = ""
    if (-not $NoZip) {
        New-Item -ItemType Directory -Force $Release | Out-Null
        $suffix = ""
        if ($NoBuiltinStrategies) { $suffix += "-lite" }
        if ($Console) { $suffix += "-console" }
        $zip = Join-Path $Release "CryptoTrading-v$Version-win64-$name$suffix.zip"
        if (Test-Path $zip) { Remove-Item $zip }
        Compress-Archive -Path $distDir -DestinationPath $zip
    }
    $size = "{0:N0} MB" -f ((Get-ChildItem $distDir -Recurse | Measure-Object Length -Sum).Sum / 1MB)
    return [pscustomobject]@{工具 = $name; 结果 = "冒烟$smoke"; 用时 = $sw.Elapsed.ToString("mm\:ss"); 大小 = $size; 产物 = $(if ($zip) { $zip } else { $exe }) }
}

if ($Tool -in "all", "nuitka")      { $Results += Pack "nuitka" "build_nuitka.py" (Join-Path $Root "dist-nuitka\CryptoTrading") }

Step "结果"
$Results | Format-Table -AutoSize
if ($Results | Where-Object { $_.结果 -notmatch "通过|跳过" }) { exit 1 }

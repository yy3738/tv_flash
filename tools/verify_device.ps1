Param(
    [string]$Serial = "",
    [switch]$Install,
    [string]$Apk = ""
)

$ErrorActionPreference = "Continue"

# ---- 定位 adb ----
$adb = "D:\Android\Sdk\platform-tools\adb.exe"
if (-not (Test-Path $adb)) {
    if ($env:ANDROID_HOME) { $adb = Join-Path $env:ANDROID_HOME "platform-tools\adb.exe" }
    elseif ($env:ANDROID_SDK_ROOT) { $adb = Join-Path $env:ANDROID_SDK_ROOT "platform-tools\adb.exe" }
}
if (-not (Test-Path $adb)) {
    Write-Host "找不到 adb，请设置 ANDROID_HOME 或修改脚本内路径。" -ForegroundColor Red
    exit 1
}

# ---- 选择设备 ----
$devices = (& $adb devices 2>$null) | Select-String "\sdevice$" | ForEach-Object { ($_ -split "\s+")[0] }
if (-not $Serial) {
    if ($devices.Count -eq 1) { $Serial = $devices[0] }
    elseif ($devices.Count -eq 0) { Write-Host "没有已连接的设备" -ForegroundColor Red; exit 1 }
    else { Write-Host "检测到多个设备，请用 -Serial 指定："; $devices; exit 1 }
}
$A = @("-s", $Serial)
Write-Host "目标设备：$Serial" -ForegroundColor Cyan

function Run([string]$cmd) {
    (& $adb @A shell $cmd 2>$null) -join "`n"
}

$results = @()
function Check([string]$name, [bool]$ok, [string]$detail) {
    $script:results += [pscustomobject]@{ 检查 = $name; 结果 = $(if ($ok) { "PASS" } else { "FAIL" }); 详情 = $detail }
}
function Note([string]$name, [string]$detail) {
    $script:results += [pscustomobject]@{ 检查 = $name; 结果 = "INFO"; 详情 = $detail }
}

# ---- 系统信息 ----
$sdk = (Run "getprop ro.build.version.sdk").Trim()
$rel = (Run "getprop ro.build.version.release").Trim()
$man = (Run "getprop ro.product.manufacturer").Trim()
$model = (Run "getprop ro.product.model").Trim()
Note "设备" "$man $model / Android $rel (API $sdk)"
if ([int]$sdk -ge 30) { Check "API 版本" $true "API $sdk（>=30，takeScreenshot 可用）" }
else { Check "API 版本" $false "API $sdk < 30，takeScreenshot 不可用" }

# ---- 触摸屏（ADR-0004 生死项）----
$ev = Run "getevent -pl"
$hasTouch = $ev -match "ABS_MT"
if ($hasTouch) { Check "触摸屏（关键）" $true "检测到 ABS_MT，dispatchGesture 可用" }
else { Check "触摸屏（关键）" $false "无触摸屏：dispatchGesture 会被系统取消，需更换注入方案（见 ADR-0004）" }

# ---- 屏幕参数 ----
$size = (Run "wm size").Trim() -replace "Physical size:\s*", ""
$den = (Run "wm density").Trim() -replace "Physical density:\s*", ""
Note "屏幕" "$size / density $den"

# ---- APK ----
if ($Install) {
    if (-not $Apk) { $Apk = Join-Path $PSScriptRoot "..\app\build\outputs\apk\debug\app-debug.apk" }
    if (Test-Path $Apk) {
        & $adb @A install -r $Apk | Out-Host
    } else {
        Write-Host "APK 不存在：$Apk" -ForegroundColor Red
    }
}
$pkg = Run "pm path com.tvflash.remote"
if ($pkg -match "package:") { Note "APK" "已安装" } else { Note "APK" "未安装（可用 -Install 安装）" }

# ---- 无障碍 ----
$acc = Run "settings get secure enabled_accessibility_services"
$accOn = (Run "settings get secure accessibility_enabled").Trim()
$accOk = ($acc -match "com.tvflash.remote") -and ($accOn -eq "1")
if ($accOk) { Check "无障碍启用" $true "已启用" }
else { Check "无障碍启用" $false "未启用：本机设置 → 无障碍 → TV Flash" }

# ---- 白名单指引 ----
Note "后台/自启白名单" "国产 ROM 需手动放行：电池优化白名单、自启动管理、后台运行白名单（TCL/海信路径各异）"

# ---- 汇总 ----
Write-Host ""
$results | Format-Table -AutoSize
$fails = @($results | Where-Object { $_.结果 -eq "FAIL" }).Count
if ($fails -gt 0) {
    Write-Host "有 $fails 项 FAIL —— 请先解决再继续（触摸屏为最高优先级）。" -ForegroundColor Yellow
} else {
    Write-Host "关键检查全部通过。" -ForegroundColor Green
}

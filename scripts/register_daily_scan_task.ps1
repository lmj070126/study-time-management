<#
.SYNOPSIS
    注册 / 注销 Windows 计划任务：每天 01:00 触发一次连续学习扫描（T3.1 每日颁奖链路）。

.DESCRIPTION
    后端 /api/internal/badges/scan 一个入口里完成了「取真实数据 → 调华为云函数②判定 →
    按唯一键落库」。本脚本只是把这个入口挂到 Windows 计划任务上：
    到了 01:00，由计划任务调用 scripts\run_daily_scan.py --trigger timer。
    和华为云的 TIMER 触发器走的是同一个入口，重复触发也只颁一次。

    SCHEDULE_TOKEN 由 run_daily_scan.py 自动从 backend\.env 读取，无需额外配置。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1
    powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1 -Remove
#>
param(
    [switch]$Remove,
    [string]$TaskName = "StudyTimeDailyBadgeScan",
    [string]$At = "01:00"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
$script = Join-Path $repo "scripts\run_daily_scan.py"

if ($Remove) {
    schtasks /Delete /TN $TaskName /F | Out-Null
    Write-Output "已删除计划任务：$TaskName"
    exit $LASTEXITCODE
}

if (-not (Test-Path $python)) { throw "找不到虚拟环境 python：$python" }
if (-not (Test-Path $script)) { throw "找不到脚本：$script" }

$action = "`"$python`" `"$script`" --trigger timer"
schtasks /Create /TN $TaskName /TR $action /SC DAILY /ST $At /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "注册计划任务失败" }

Write-Output "已注册计划任务：$TaskName"
Write-Output "  时间：每天 $At"
Write-Output "  命令：$action"
Write-Output "  查看：schtasks /Query /TN $TaskName /V /FO LIST"
Write-Output "  立即验证：$python `"$script`" --trigger timer"
Write-Output "  注销：powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1 -Remove"

<#
.SYNOPSIS
  演示数据复位脚本：重跑 seed、清理测试残留与旧勋章、触发一次扫描颁奖。

.DESCRIPTION
  录屏/演示前执行，可反复运行。默认使用仓库内 .venv 与应用账号配置（backend/.env）。
  seed 过程中会提示输入 MySQL root 密码与演示密码（建议统一输入 Maomao070126）。

  注意：本脚本是「彻底复位」——会删除所有非 [DEMO] 开头的任务及其学习记录，
  并删除全部已获勋章、把勋章门槛改回 7 天。
  只想补演示数据、保留正常使用数据时，请用 scripts/reset_demo_min.ps1（最小化复位）。

.EXAMPLE
  .\scripts\reset_demo.ps1
  .\scripts\reset_demo.ps1 -SkipSeed          # 只清残留与颁奖，不重置数据
  .\scripts\reset_demo.ps1 -SkipScan          # 不触发扫描
#>
param(
  [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
  [string]$MysqlExe = "D:\study-time-env\MySQL\MySQL Server 8.0\bin\mysql.exe",
  [switch]$SkipSeed,
  [switch]$SkipScan
)

$ErrorActionPreference = "Stop"
$python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$envPath = Join-Path $RepoRoot "backend\.env"

if (-not (Test-Path $python)) { throw "找不到 $python，请先创建 venv 并安装依赖" }
if (-not (Test-Path $envPath)) { throw "找不到 backend/.env，请先按 .env.example 配置" }

# backend/.env 必须用 UTF-8 读取（PowerShell 默认编码会把中文读乱）
$envText = [System.IO.File]::ReadAllText($envPath)
$envLines = $envText -split "`r?`n"
function Get-Setting([string]$key) {
  $line = $envLines | Where-Object { $_ -match "^$key=" } | Select-Object -First 1
  if (-not $line) { return "" }
  return ($line -replace ("^" + [regex]::Escape($key) + "="), "")
}
$dbName = Get-Setting "DB_NAME"
$dbUser = Get-Setting "DB_USER"
$dbPass = Get-Setting "DB_PASSWORD"
$scheduleToken = Get-Setting "SCHEDULE_TOKEN"
$cloudMode = Get-Setting "CLOUD_MODE"

Write-Host "=== 0/4 检查服务端口（3306/8000/9101/9102/5173）===" -ForegroundColor Cyan
$ports = @(3306, 8000, 9101, 9102, 5173)
$missing = @()
foreach ($port in $ports) {
  $ok = [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
  if ($ok) { Write-Host "  OK   $port" } else { Write-Host "  --   $port 未监听" -ForegroundColor Yellow; $missing += $port }
}
if ($missing.Count -gt 0) {
  Write-Host "提示：请先启动缺失服务（MySQL80 / uvicorn / 两个替身 / npm run dev）再复位。" -ForegroundColor Yellow
}
if ($cloudMode -ne "sdk") {
  Write-Host "提示：当前 CLOUD_MODE=$cloudMode；演示/录屏请确认 backend/.env 为 CLOUD_MODE=sdk 并重启 API。" -ForegroundColor Yellow
}

if (-not $SkipSeed) {
  Write-Host "=== 1/4 重跑种子数据（按当天回溯 4 个完整周）===" -ForegroundColor Cyan
  Write-Host "  交互输入：MySQL root 密码 → 演示密码（两遍，建议 Maomao070126）"
  & $python (Join-Path $RepoRoot "scripts\seed_demo.py")
  if ($LASTEXITCODE -ne 0) { throw "seed_demo.py 执行失败" }
} else {
  Write-Host "=== 1/4 跳过 seed（-SkipSeed）===" -ForegroundColor DarkGray
}

# 1.5）跨天保护：确认 demo6_s03 的七连数据包含「今天」。
# seed 按运行当天生成 7 天（含今天）；若跨天那次 seed 未真正执行（如 -SkipSeed 或密码输入失败），
# 这里检测并补录一条今天的记录，避免「连续 7 天」演示时不含今天。
Write-Host "=== 1.5/4 校验 demo6_s03 的连续学习是否包含今天 ===" -ForegroundColor Cyan
$env:MYSQL_PWD = $dbPass
$todayCountSql = "SELECT COUNT(*) FROM study_records AS r JOIN users AS u ON u.id = r.student_id WHERE u.username = 'demo6_s03' AND DATE(DATE_ADD(r.started_at, INTERVAL 8 HOUR)) = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR));"
$todayCount = (& $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName -N -B -e $todayCountSql | Select-Object -First 1)
if ([string]::IsNullOrWhiteSpace($todayCount)) { $todayCount = 0 }
$todayCount = [int]$todayCount
if ($todayCount -gt 0) {
  Write-Host "  今天已有 demo6_s03 记录 $todayCount 条，无需补录" -ForegroundColor Green
} else {
  Write-Host "  今天没有 demo6_s03 的记录，补录一条 10 分钟记录（[DEMO] seven-day streak）" -ForegroundColor Yellow
  $fixSql = @"
INSERT INTO focus_sessions
  (student_id, task_id, planned_minutes, rest_minutes, started_at, ended_at, status)
SELECT u.id, t.id, 10, 5,
       DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE), UTC_TIMESTAMP(), 'completed'
FROM users AS u
JOIN tasks AS t ON t.student_id = u.id AND t.title = '[DEMO] seven-day streak'
WHERE u.username = 'demo6_s03'
LIMIT 1;
INSERT INTO study_records
  (focus_session_id, student_id, subject_id, started_at, ended_at, minutes, rating)
SELECT f.id, f.student_id, t.subject_id, f.started_at, f.ended_at, 10, 4
FROM focus_sessions AS f
JOIN tasks AS t ON t.id = f.task_id
WHERE f.id = LAST_INSERT_ID();
"@
  $fixSql | & $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName
  if ($LASTEXITCODE -ne 0) { throw "补录今日连续学习记录失败" }
  Write-Host "  已补录今天的 10 分钟记录" -ForegroundColor Green
}

Write-Host "=== 2/4 清理测试残留任务（[TEST]/[CHECK]）与旧勋章 ===" -ForegroundColor Cyan
$sql = @"
-- seed 只会创建 [DEMO] 开头的种子任务；其余任务都是测试/手工残留，统一清除
DELETE r FROM study_records AS r
JOIN focus_sessions AS f ON f.id = r.focus_session_id
JOIN tasks AS t ON t.id = f.task_id
WHERE t.title NOT LIKE '[DEMO]%';
DELETE f FROM focus_sessions AS f
JOIN tasks AS t ON t.id = f.task_id
WHERE t.title NOT LIKE '[DEMO]%';
DELETE FROM tasks WHERE title NOT LIKE '[DEMO]%';
-- 恢复演示用的勋章门槛（管理员测试时可能改过）
UPDATE badge_rules SET required_days = 7, enabled = TRUE WHERE badge_code = 'streak_7d';
DELETE FROM user_badges;
"@
$env:MYSQL_PWD = $dbPass
$sql | & $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName
if ($LASTEXITCODE -ne 0) { throw "清理 SQL 执行失败（检查 MysqlExe 路径与 .env 账号）" }
Write-Host "  已清理测试任务与旧勋章" -ForegroundColor Green

if (-not $SkipScan) {
  Write-Host "=== 3/4 触发一次扫描，给连续 7 天的学生颁奖 ===" -ForegroundColor Cyan
  $env:SCHEDULE_TOKEN = $scheduleToken
  & $python (Join-Path $RepoRoot "scripts\run_daily_scan.py") --trigger manual
  if ($LASTEXITCODE -ne 0) { throw "扫描触发失败（检查 API 是否运行、SCHEDULE_TOKEN 是否正确）" }
} else {
  Write-Host "=== 3/4 跳过扫描（-SkipScan）===" -ForegroundColor DarkGray
}

Write-Host "=== 4/4 校验复位结果 ===" -ForegroundColor Cyan
$check = @"
SELECT
  (SELECT COUNT(*) FROM user_badges) AS badges,
  (SELECT COUNT(*) FROM tasks) AS tasks,
  (SELECT COUNT(*) FROM study_records
   WHERE DATE(DATE_ADD(started_at, INTERVAL 8 HOUR))
       = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR))) AS today_records,
  (SELECT COUNT(*) FROM study_records AS r
   JOIN users AS u ON u.id = r.student_id
   WHERE u.username = 'demo6_s03'
     AND DATE(DATE_ADD(r.started_at, INTERVAL 8 HOUR))
       = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR))) AS s03_today;
"@
$check | & $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName

Write-Host ""
Write-Host "复位完成。预期：badges=1、tasks=4（仅 [DEMO] 种子任务）、today_records>0、s03_today>0（含今天才能演示连续 7 天）。" -ForegroundColor Green
Write-Host "若前面 seed 是当天首次运行，刷新学生端页面即可看到今日/本周数据与黄色「连续学习 7 天」胶囊。" -ForegroundColor Green

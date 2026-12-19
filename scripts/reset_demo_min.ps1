<#
.SYNOPSIS
  最小化演示数据复位：只保证演示数据可用，不删除正常使用数据。

.DESCRIPTION
  与 reset_demo.ps1（彻底复位）的区别：
  - 本脚本只动 [DEMO] 种子任务与 demo6_s03 的勋章；
  - 不主动删除非 [DEMO] 任务；种子任务关联记录会被重建，且种子脚本会恢复演示科目；
  - 仅可操作独立本地演示库，存在非演示账号时直接拒绝。
  - 默认重跑 seed（演示账号密码会被重置为输入值；跨天时重建 4 个完整周与连续 7 天数据）。

  步骤：
  1) 检查服务端口与 CLOUD_MODE（只提示，不阻塞）
  2) 重跑 seed（-SkipSeed 可跳过）
  3) 校验 demo6_s03 今天是否有记录，缺失则补录（只插入，不删除）
  4) 清理 demo6_s03 的旧勋章（只清该演示账号，其他学生勋章不动）
  5) 触发一次扫描补发勋章（INSERT IGNORE，只增不删）
  6) 输出校验结果

.EXAMPLE
  .\scripts\reset_demo_min.ps1
  .\scripts\reset_demo_min.ps1 -SkipSeed      # 不重建种子数据，只补今日记录与勋章
  .\scripts\reset_demo_min.ps1 -SkipScan      # 不触发扫描
#>
param(
  [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
  [string]$MysqlExe = "mysql.exe",
  [switch]$SkipSeed,
  [switch]$SkipScan
)

$ErrorActionPreference = "Stop"
# Resolve PATH or an explicitly supplied executable; never assume a teammate's machine path.
if (Test-Path -LiteralPath $MysqlExe -PathType Leaf) {
  $MysqlExe = (Resolve-Path -LiteralPath $MysqlExe).Path
} else {
  $command = Get-Command -Name $MysqlExe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $command) { throw "找不到 MySQL 客户端。请将 mysql.exe 加入 PATH，或传入 -MysqlExe 的完整路径。" }
  $MysqlExe = $command.Source
}
$python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$envPath = Join-Path $RepoRoot "backend\.env"

if (-not (Test-Path $python)) { throw "找不到 $python，请先创建 venv 并安装依赖" }
if (-not (Test-Path $envPath)) { throw "找不到 backend/.env，请先按 .env.example 配置" }

# Use the same dotenv parser as the API, including quoted passwords and BOM.
$configJson = & $python -c "import json,sys; from dotenv import dotenv_values; print(json.dumps(dict(dotenv_values(sys.argv[1],encoding='utf-8-sig'))))" $envPath
if ($LASTEXITCODE -ne 0) { throw "无法读取本地 .env" }
$config = $configJson | ConvertFrom-Json
$dbName = $config.DB_NAME
$dbUser = $config.DB_USER
$dbPass = $config.DB_PASSWORD
$scheduleToken = $config.SCHEDULE_TOKEN
$cloudMode = $config.CLOUD_MODE

# seed_demo.py is intentionally fixed to local 3306/study_time_db; reject all mismatches.
if (@("127.0.0.1", "localhost") -notcontains $config.DB_HOST -or
    "$($config.DB_PORT)" -ne "3306" -or $dbName -cne "study_time_db") {
  throw "拒绝复位：只允许独立的本机 3306/study_time_db 演示库。"
}
if ([string]::IsNullOrWhiteSpace($dbUser) -or [string]::IsNullOrWhiteSpace($dbPass)) {
  throw "未配置有效 MySQL 应用账号。"
}
$previousMysqlPwd = $env:MYSQL_PWD
$previousToken = $env:SCHEDULE_TOKEN
try {
$env:MYSQL_PWD = $dbPass
# Read-only preflight: only the project's 13 seed accounts may exist.
$scopeSql = "SELECT COUNT(*) FROM users WHERE BINARY username NOT IN ('demo6_s01','demo6_s02','demo6_s03','demo6_s04','demo6_s05','demo6_s06','demo4_s01','demo4_s02','demo4_s03','demo4_s04','demo_teacher4','demo_teacher6','demo_admin');"
$scopeCount = (& $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName -N -B -e $scopeSql | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($scopeCount) -or "$scopeCount".Trim() -ne "0") {
  throw "拒绝复位：库中存在非演示账号，或无法验证数据库范围。请创建独立演示环境。"
}
Write-Host "本次只用于可丢弃的本机 study_time_db。种子重跑会重建演示记录、重置演示账号密码，并可能变更演示科目；请先备份。"
if ((Read-Host "确认是独立演示库，请输入 RESET DEMO") -cne "RESET DEMO") {
  throw "已取消，没有执行复位写入。"
}

Write-Host "=== 0/5 检查服务端口（只提示，不阻塞）===" -ForegroundColor Cyan
foreach ($port in @(3306, 8000, 9101, 9102, 5173)) {
  if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "  OK   $port"
  } else {
    Write-Host "  --   $port 未监听" -ForegroundColor Yellow
  }
}
if ($cloudMode -ne "sdk") {
  Write-Host "提示：当前 CLOUD_MODE=$cloudMode；演示请确认 backend/.env 为 CLOUD_MODE=sdk 并重启 API。" -ForegroundColor Yellow
}

if (-not $SkipSeed) {
  Write-Host "=== 1/5 重跑 seed（只重建 [DEMO] 任务与记录，不动其他数据）===" -ForegroundColor Cyan
  Write-Host "  交互输入：MySQL root 密码 → 演示密码（两遍）"
  & $python (Join-Path $RepoRoot "scripts\seed_demo.py")
  if ($LASTEXITCODE -ne 0) { throw "seed_demo.py 执行失败" }
} else {
  Write-Host "=== 1/5 跳过 seed（-SkipSeed）===" -ForegroundColor DarkGray
}

Write-Host "=== 2/5 校验 demo6_s03 今天是否有记录 ===" -ForegroundColor Cyan
$env:MYSQL_PWD = $dbPass
$todayCountSql = "SELECT COUNT(*) FROM study_records AS r JOIN users AS u ON u.id = r.student_id WHERE u.username = 'demo6_s03' AND DATE(DATE_ADD(r.started_at, INTERVAL 8 HOUR)) = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR));"
$todayCount = (& $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName -N -B -e $todayCountSql | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($todayCount)) { throw "读取现有记录失败；未继续复位。" }
$todayCount = [int]$todayCount
if ($todayCount -gt 0) {
  Write-Host "  今天已有 demo6_s03 记录 $todayCount 条，无需补录" -ForegroundColor Green
} else {
  Write-Host "  今天没有 demo6_s03 的记录，补录一条 10 分钟记录（只插入）" -ForegroundColor Yellow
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

Write-Host "=== 3/5 清理 demo6_s03 的旧勋章（只清该演示账号）===" -ForegroundColor Cyan
$delSql = "DELETE ub FROM user_badges AS ub JOIN users AS u ON u.id = ub.student_id WHERE u.username = 'demo6_s03';"
$delSql | & $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName
if ($LASTEXITCODE -ne 0) { throw "清理 demo6_s03 旧勋章失败" }
Write-Host "  已清理（其他学生的勋章不受影响）" -ForegroundColor Green

if (-not $SkipScan) {
  Write-Host "=== 4/5 触发一次扫描补发勋章（只增不删）===" -ForegroundColor Cyan
  $env:SCHEDULE_TOKEN = $scheduleToken
  & $python (Join-Path $RepoRoot "scripts\run_daily_scan.py") --base http://127.0.0.1:8000 --trigger manual
  if ($LASTEXITCODE -ne 0) { throw "扫描触发失败（检查 API 是否运行、SCHEDULE_TOKEN 是否正确）" }
} else {
  Write-Host "=== 4/5 跳过扫描（-SkipScan）===" -ForegroundColor DarkGray
}

Write-Host "=== 5/5 校验结果 ===" -ForegroundColor Cyan
$check = @"
SELECT
  (SELECT COUNT(*) FROM study_records
   WHERE DATE(DATE_ADD(started_at, INTERVAL 8 HOUR)) = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR))) AS today_records,
  (SELECT COUNT(*) FROM study_records AS r
   JOIN users AS u ON u.id = r.student_id
   WHERE u.username = 'demo6_s03'
     AND DATE(DATE_ADD(r.started_at, INTERVAL 8 HOUR)) = DATE(DATE_ADD(UTC_TIMESTAMP(), INTERVAL 8 HOUR))) AS s03_today,
  (SELECT COUNT(*) FROM user_badges AS ub
   JOIN users AS u ON u.id = ub.student_id WHERE u.username = 'demo6_s03') AS s03_badges,
  (SELECT COUNT(*) FROM user_badges) AS all_badges,
  (SELECT COUNT(*) FROM tasks WHERE title LIKE '[DEMO]%') AS demo_tasks,
  (SELECT COUNT(*) FROM tasks) AS all_tasks;
"@
$check | & $MysqlExe -h 127.0.0.1 -P 3306 -u $dbUser $dbName
if ($LASTEXITCODE -ne 0) { throw "复位后校验失败" }

Write-Host ""
Write-Host "最小化复位完成。预期：s03_today>0、s03_badges=1；all_tasks 可能大于 demo_tasks（学生自己的任务保留，不会被删）。" -ForegroundColor Green
Write-Host "注意：种子任务关联记录会重建；旧彻底复位脚本已禁用。" -ForegroundColor Green
} finally {
  if ($null -eq $previousMysqlPwd) { Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue } else { $env:MYSQL_PWD = $previousMysqlPwd }
  if ($null -eq $previousToken) { Remove-Item Env:SCHEDULE_TOKEN -ErrorAction SilentlyContinue } else { $env:SCHEDULE_TOKEN = $previousToken }
}

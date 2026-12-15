# 第 3 周补修验证记录

日期：2026-12-15　范围：T3.1 日期边界、T3.4 可改门槛、T3.1 每日定时颁奖链路

## 1. 新增用例

```powershell
$env:DEMO_PASSWORD = "DemoStudy2026"
.\.venv\Scripts\python.exe -m unittest tests.test_week3_date_and_chain -v
```

结果：**10 条全部通过**（约 0.3 秒）。

| 用例 | 结果 |
|---|---|
| test_backend_grace_today_missing | ok — 今天无记录不算断签，从昨天数，7 天 / 起点正确 |
| test_backend_two_days_missing_is_a_break | ok — 昨天与今天都无记录才断签 |
| test_backend_cross_day_counts_on_local_day | ok — 跨年 12-29 → 1-4 连续 7 天 |
| test_cloud_streak_not_capped_at_seven | ok — 云端连续 12 天不被截断 |
| test_cloud_grace_and_break | ok — 云端与后端同一口径 |
| test_threshold_above_seven_is_awardable | ok — 门槛 10 天、连续 10 天可授奖 |
| test_extending_streak_keeps_start_and_skips | ok — 延长后起点不变，同一轮跳过 |
| 集成 test_01_long_streak_awards_once_with_stable_start | ok — 10 天连续只写 1 条、起点为 10 天前；"次日"再扫新增 0 |
| 集成 test_02_threshold_above_seven | ok — 云端返回 required_days=10、inserted=1、window.days=10 |
| 集成 test_03_cloud_timer_callback_awards_real_data | ok — 定时器原始事件 → 回调后端 → 真实扫描 → 落库 1 条；重复触发仍 1 条 |

## 2. 真云自检（更新后的函数②）

已把新代码部署到函数②（账号 project `01a1f69240e77c938507f484e84dd463`，
触发器 `3b9d6405-ecbd-46a2-9b4f-c0badfb9c4a7` 保持 ACTIVE）：

```powershell
$rows = Import-Csv "C:\Users\LENOVO\Downloads\credentials.csv"
$env:HW_AK = $rows[0].'Access Key Id'; $env:HW_SK = $rows[0].'Secret Access Key'
$env:HW_REGION = "cn-north-4"; $env:NO_PROXY = "*"
.\.venv\Scripts\python.exe cloud\daily_scan\deploy.py
.\.venv\Scripts\python.exe cloud\daily_scan\verify_cloud.py --runs 3
```

- 部署：`函数已存在，更新代码 … 完成：updated`，触发器写法正确、保持 ACTIVE；
- 自检：六项全部 PASS，digest 与第 3 周记录一致（`682f843c…` / `79462b6d…` / `4850c397…`），
  时延 327 / 339 / 371 ms。

## 3. 每日定时链路

**云端回调能力**：函数② 在定时器原始事件（`trigger_type=TIMER` 且不带 `records`）
且配置了 `CALLBACK_URL` 时，POST 到后端 `/api/internal/badges/scan`（带 `X-Schedule-Token`）。
集成用例 `test_03` 在本机实测：定时事件 → 回调 → 真实数据扫描 → 落库 1 条，重复触发仍 1 条。

**本机每日自动触发**（因为本机后端在 127.0.0.1、公网函数访问不到）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1
```

已注册 Windows 计划任务 `StudyTimeDailyBadgeScan`，每天 01:00 运行
`scripts\run_daily_scan.py --trigger timer`（见 `schtasks /Query /TN StudyTimeDailyBadgeScan`）。
手工验证连跑两次：

```
扫描号 scan-2026-12-15  digest 19c6be0e31df2244  触发源 timer  业务日 2026-12-15
窗口 2026-12-09 ~ 2026-12-15（7 天，UTC+08:00）
学生 10  达标 1  新增 0  跳过 2  云函数耗时 0 ms
（第二次结果相同，新增仍为 0）
```

## 4. 后端全量回归

```powershell
$env:DEMO_PASSWORD = "DemoStudy2026"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

结果：**Ran 156 tests in 208.0s — FAILED (failures=1, skipped=1)**。
155 条通过、1 条跳过、1 条失败；唯一的失败是第 4 周用例 `test_week4_concurrency.py::test_07`
的过期断言（见下），与本轮第 3 周改动无关。中途为跑通第 4 周留下的测试，补做了两项**本机环境**修复
（未改代码、未提交）：

- 数据库升到仓库 `scripts/schema.sql` 的当前结构：`tasks.recurring`、`focus_sessions.is_test`
  两列与 `chk_focus_minutes` 约束（`rest_minutes >= 0`）；
- `backend/.env` 补 `FOCUS_DEMO_MODE=true`（第 4 周测试需要；演示模式只做流程模拟，
  不生成学习记录，这正是第 1 周 T1.5 的修复内容，本轮未删任何 10 秒演示模式代码）。

> 已知遗留：`tests/test_week4_concurrency.py::test_07` 断言测试模式按计划分钟数记账
> （`body["minutes"] == 25`），与第 1 周 T1.5「演示模式不生成正式学习记录（minutes=0）」冲突，
> 属于第 4 周用例的过期断言，不在本轮改动范围，未修改。

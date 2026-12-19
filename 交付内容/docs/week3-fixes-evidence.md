# 第 3 周补修验证记录

日期：2026-12-15　范围：T3.1 日期边界、T3.4 可改门槛、T3.1 每日定时颁奖链路

## 1. 新增用例

```powershell
$env:DEMO_PASSWORD = "<demo 密码>"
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

**2026-12-19 真云端到端取证**：在函数② 上临时加了一个每分钟的 TIMER 触发器
（`probe-chain-1min`，与每日 `daily-scan-0100` 并存）、把本机后端经临时隧道配为
`CALLBACK_URL`、后端以 `CLOUD_MODE=sdk` 调真云函数②。结果：12:13:05 自动写入
`demo6_s03` 的勋章 1 条（`user_badges id=60`），随后两次触发 `应颁=0 新增=0 跳过=1`。
原始日志、数据库行与华为云调用统计见 **`docs/week3-timer-chain-evidence.md`**。
取证后已删除探针触发器、清空函数环境变量、关闭隧道、后端切回 stub。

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

> 上面这段是 2026-12-15 的原始输出，当时 `skipped_existing` 还在重复计数（达标 1 人却显示`跳过 2`）；
> 2026-12-19 修复后同一场景为 `跳过 1`，见 `docs/week3-fixes.md` 第四节。

## 4. 后端全量回归

```powershell
$env:DEMO_PASSWORD = "<demo 密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

结果（2026-12-19，同步到 main `7ff4b0a` 之后复跑）：**Ran 157 tests in 207.7s — OK (skipped=1)**。
比 12-15 多出 1 条：`test_07_skipped_existing_is_not_double_counted`（见 `docs/week3-fixes.md` 第四节）。

> 12-15 时全量里还有 1 条失败是第 4 周用例 `test_week4_concurrency.py::test_07` 的过期断言
> （要求测试模式按计划分钟数记 25 分钟，与第 1 周 T1.5「演示模式不生成学习记录」冲突）。
> 该断言已由远端提交 `08a5e19` 改成 `test_07_demo_mode_disabled_by_default`，
> 本地同步 main（`7ff4b0a`）后全量转绿，本轮的补修没有动它。

中途为跑通第 4 周留下的测试，补做了两项**本机环境**修复（未提交）：

- 数据库升到仓库 `scripts/schema.sql` 的当前结构：`tasks.recurring`、`focus_sessions.is_test`
  两列与 `chk_focus_minutes` 约束（`rest_minutes >= 0`）；
- `backend/.env` 的 `FOCUS_DEMO_MODE` 保持默认 `false`（第 4 周修复后测试要求默认关闭；
  10 秒演示模式代码仍在，只是按 T1.5 设计 opt-in）。

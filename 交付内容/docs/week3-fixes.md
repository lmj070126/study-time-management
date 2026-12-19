# 第 3 周补修记录：连续天数日期边界、可改门槛、每日定时链路

依据评审给出的执行顺序表，第 3 周有两项需要补修，本次按清单完成，未改动其它代码：

| 顺序 | 周次/任务 | 工作 | 完成标准 |
|---|---|---|---|
| 4 | 第 3 周 T3.1、T3.4 | 修复 7 天连续学习的日期边界和可修改勋章门槛 | 跨日、断签、不同门槛均计算正确 |
| 5 | 第 3 周 T3.1 | 打通华为云每日定时颁奖完整链路 | 自动触发真实数据扫描，符合条件只颁一次 |

## 一、日期边界与可修改门槛

### 修复前的问题

1. **今天无记录直接判 0**：`current_streak` 从"今天"往回数，今天还没有记录就返回 0。
   每日 01:00 的定时扫描正好落在"新的一天刚开始"的时刻，学生当天不可能有记录，
   于是扫描永远判 0、发不出勋章；学生端勋章进度在清晨也会显示 0 天，与总览页显示不一致
   （总览页本来就是"今天没有就从前一天数"）。
2. **云端最多回溯 7 天**：函数② 的连续天数被 `WINDOW_DAYS = 7` 截断，带来两个后果：
   - 连续超过 7 天的人，算出来的起点每天后移一天（`连续区间起点`变了），
     唯一键 `(student_id, badge_rule_id, streak_start_date)` 拦不住，于是**每天都重复发一条勋章**；
   - 管理员把门槛改到 7 天以上（1–365 可调）时，连续天数永远显示 7，**永远不达标**。
3. **后端只取最近 7 天记录**：`scheduled._collect` 的窗口同样是 7 天，与上一条叠加。

### 修复后

| 位置 | 改动 |
|---|---|
| `backend/app/analytics_metrics.py` | `current_streak`：今天有记录从今天数；今天没记录不算断签，从昨天数；昨天也没有才算断签返回 0。连续起点仍是这段连续的第一天 |
| `cloud/daily_scan/index.py` | `current_streak` 同一口径，并且**去掉 7 天上限**，回溯到真正的断签处；`window` 按 `max(7, required_days)` 展示 |
| `backend/app/scheduled.py` | `_collect` 不再设 7 天下界，把 as_of 及以前的全部记录日交给云端（上界仍卡在 as_of 当天结束，防止未来记录混入）；`window.days = max(7, required_days)` |

效果：

- 跨日：按 UTC+8 本地日期计连续，跨月/跨年连续 7 天正常计数（用例覆盖 12-29 → 1-4）；
- 断签：昨天与今天都没有记录才算断签；断签后重新计算，不补发旧勋章；
- 不同门槛：门槛 1–365 都可配；10 天连续 + 门槛 10 天能正确达标并发放；
- 连续超过 7 天：起点保持不变，同一轮只颁一次（10 天连续在 7 天门槛下只发 1 条）。

## 二、华为云每日定时颁奖完整链路

### 原来断在哪

原来的链路只到"云端判定"：华为云 TIMER 每天 01:00 触发函数②，但定时事件里
**没有任何学生数据**，函数只能返回空判定；后端落库要等人工跑 `scripts/run_daily_scan.py`。
也就是说"定时"和"颁奖"没有接起来。

### 现在怎么接

```
华为云 TIMER（每天 01:00）
      │  触发事件只带时间/触发器信息，不带数据
      ▼
函数② study-time-daily-scan
      │  识别"定时器原始事件"且配置了 CALLBACK_URL
      │  POST {"trigger":"timer","as_of":"..."}  + X-Schedule-Token
      ▼
后端 /api/internal/badges/scan
      │  从 MySQL 取该业务日之前的全部有效记录
      │  调同一个函数② 判定（这次事件带 records，函数不会再回调，无递归）
      ▼
按 user_badges 唯一键落库（已颁过的起点跳过）→ 符合条件只颁一次
```

- 函数② 需要三个环境变量：`CALLBACK_URL`（后端扫描地址）、`SCHEDULE_TOKEN`（与后端 .env 相同）、
  `CALLBACK_TIMEOUT_SECONDS`（可选，默认 25）。未配置时返回 `dispatch.status=skipped`，不影响判定；
- 触发条件严格限定为"定时器原始事件"（`trigger_type=TIMER` 且事件里没有 `records`），
  后端自己调用函数② 时一定带 `records`，所以不会互相回调；
- 本机演示时后端在 `127.0.0.1`，公网函数访问不到，用本机计划任务代替第 1 步：
  `scripts/register_daily_scan_task.ps1` 注册每天 01:00 调用
  `scripts/run_daily_scan.py --trigger timer` 的计划任务，走的是同一个后端入口、同一套判定。
  任务用的 `SCHEDULE_TOKEN` 由脚本自动从 `backend/.env` 读取，无需另外配置。

## 三、验证

新增 `tests/test_week3_date_and_chain.py`（10 条），分纯函数与集成两层：

| 用例 | 验证点 |
|---|---|
| backend_grace_today_missing | 今天无记录不算断签，从昨天数，7 天与起点正确 |
| backend_two_days_missing_is_a_break | 昨天与今天都无记录才断签 |
| backend_cross_day_counts_on_local_day | 跨年连续 7 天（12-29 → 1-4）计数正确 |
| cloud_streak_not_capped_at_seven | 云端连续 12 天不被截断，起点为真正第一天 |
| cloud_grace_and_break | 云端与后端同一口径 |
| threshold_above_seven_is_awardable | 门槛 10 天时 10 天连续可授奖 |
| extending_streak_keeps_start_and_skips | 连续延长后起点不变，同一轮跳过 |
| 集成 test_01 | 10 天连续扫描：只写 1 条，起点为 10 天前；以"第二天"再扫新增 0 |
| 集成 test_02 | 门槛调到 10 天：扫描返回 required_days=10、inserted=1、window.days=10 |
| 集成 test_03 | 模拟定时器原始事件 → 回调后端 → 真实数据扫描 → 落库 1 条；重复触发仍 1 条 |

另外把 `test_badge_reminder_rules.py` 里"今天无记录→0"的断言改成新口径，并补一条
"昨天与今天都无记录才算断签"。

真实运行结果见 `docs/week3-fixes-evidence.md`。

## 四、skipped_existing 重复计数修复（2026-12-19）

**现象**：一次扫描里，云端对已颁过的学生给出 `action = "skip_existing"`。
`run_scan` 先按 decisions 数了一遍，`_persist` 又把同一批 `skip_existing` 数了一遍，
于是 `summary.skipped_existing` 是真实值的两倍（例如只有 1 人已颁过，却显示 2）。

**修复**：`_persist` 只统计 `action == "award"` 的行，返回
`(真正插入数, 并发下被唯一键忽略数)`；云端的 `skip_existing` 只由 `run_scan` 数一次，
再把 `ignored` 加上去。`dry_run` 时 skipped_existing = 云端判定的 skip_existing 数。

**回归**：`tests/test_scheduled_scan.py::test_07_skipped_existing_is_not_double_counted`
连续扫两次：第二次 `inserted = 0` 且 `skipped_existing == eligible`（每人只数一次），
第三次结果相同。

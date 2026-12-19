# 休息提醒（T2.4）

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/reminders/break-check` | 记时结束后触发检查：当日累计跨过 180 分钟且当天未提示过，就写入标记并返回提示 |
| GET | `/api/reminders/today` | 只读状态：今日累计分钟、阈值、是否已提示、距阈值还差多少 |

均仅学生角色可访问，教师调用返回 403。

### POST /api/reminders/break-check

```json
{
  "should_remind": true,
  "minutes_today": 180,
  "threshold_minutes": 180,
  "reminder_type": "break_180",
  "already_reminded": true,
  "today": "2026-12-03"
}
```

`should_remind` 表示"本次调用是否新产生了提示"，`already_reminded` 表示"今天是否已经提示过"。
前端据此决定弹不弹窗：只在 `should_remind=true` 时弹，避免刷新页面重复打扰。

### GET /api/reminders/today

```json
{
  "today": "2026-12-03",
  "minutes_today": 181,
  "threshold_minutes": 180,
  "already_reminded": true,
  "remaining_minutes": 0
}
```

## 判定规则

1. 累加当日（**UTC+8 本地日**）`study_records.minutes`，不是自然日 UTC；
2. `minutes_today >= 180` 且该学生当天没有 `break_180` 标记时，判定为应提示；
3. 标记写入 `daily_reminders`，唯一键 `(student_id, study_date, reminder_type)`，
   用 `ON DUPLICATE KEY UPDATE id = id` 吸收并发，`rowcount == 1` 才算"本次真提示"；
4. 跨过 180 之后继续学（181、200……）不会再提示，因为标记已存在。

第 2、4 条合起来实现"只在跨过 180 的那一刻提示一次"，不靠前端去重，也不靠内存变量——
服务重启、换标签页、多设备同时打开，结果都一样。

## 实测结果（2026-12-03）

账号 `demo4_s01`，通过 SQL 精确控制今日累计分钟：

| 累计分钟 | `should_remind` | `already_reminded` | 说明 |
|---|---|---|---|
| 179 | false | false | 阈值下不提示 |
| 180 | **true** | true | 刚刚跨过阈值，提示一次 |
| 181 | false | true | 已提示过，静默 |
| GET /today | — | true | 返回 181 分钟、剩余 0 |

标记表核对：`daily_reminders` 中 `(student_id=7, 2026-12-03, break_180)` 唯一键仅 **1 行**。

并发验证：先删标记，再同时发两个 `break-check`，结果一个 `should_remind=true`、
一个 `false`，库中仍只有 1 行。

测试文件：`tests/test_reminder_api.py`（5 项通过：契约、阈值下不提示、剩余分钟一致、
重复调用不二次提示、教师 403）。
纯函数单测：`tests/test_badge_reminder_rules.py` 的 `reminder_decision` 用例。

## 未做

- 提醒的**展示形态**（弹窗/横幅/系统通知）属第 2 周 T2.5 前端范畴；
- 阈值目前是常量 `180`，第 3 周若要做"可配置阈值"需迁到规则表；
- 定时轮询触发（不依赖前端主动调用）属 T3.1。

# 统计与规则口径（T2.1）

纯函数实现位于 `backend/app/analytics_metrics.py`，单测位于 `tests/test_subject_ratio_metrics.py`
与 `tests/test_badge_reminder_rules.py`，共 28 项通过（含 T2.2 的占比用例）。

## 1. 本地日切分

- 数据库 `study_records.started_at` 存 UTC；
- 统计一律按 **UTC+8** 切日：`local_study_date(utc_dt) = utc_dt + 8h 的日期`；
- 边界样例：`2026-12-01 16:30 UTC` 属于 `2026-12-02`；`15:59 UTC` 仍属 `2026-12-01`。

同一天两段数学各 25 分钟，合计 50 分钟，不按"记录条数"计数。

## 2. 连续学习天数

`current_streak(recorded_dates, today_local) -> (天数, 起始日期)`

- **从今天往回数**；今天还没有记录时，今天这个自然日尚未结束，不算断签，从昨天往回数
  （每日 01:00 的定时扫描也依靠这一条，不会因为"新的一天刚开始"而清零）；
- 昨天与今天都没有记录才算断签，返回 0；不计算"历史最长连续"，断签即重开；
- 起始日期用于绑定勋章，是防止重复颁发的关键字段；继续学习只是延长连续区间，起点不变。

断签样例：记录日 `今天、-1、-2、-4、-5、-6`，中间 `-3` 缺失 → 连续 3 天，起始为 `-2`。

## 3. 勋章判定

`badge_decision(...) -> {streak_days, streak_start_date, eligible, should_insert}`

- `eligible`：连续天数 ≥ 规则要求；默认 7 天，管理员可在 1–365 之间修改（T3.4 已支持改门槛）；
- `should_insert`：只有"达标且该起始日期没颁过"才写 `user_badges`；
- 连续期延长时 `streak_start_date` 保持不变，因此重复触发不会重复颁发；
- 断签后重新连满 7 天，起始日期变了，属于新的连续期，应正常颁发。

## 4. 180 分钟休息提醒

`reminder_decision(minutes_today, already_reminded, threshold=180) -> bool`

| 当日累计 | 已有服务端标记 | 是否提示 |
|---|---|---|
| 179 | 否 | 否 |
| 180 | 否 | 是 |
| 181 | 是 | 否 |
| 181 | 否（标记丢失） | 是（兜底，避免永久静默） |

"已提示过"的判据是 `daily_reminders` 的唯一键 `(student_id, study_date, reminder_type)`，
不依赖内存变量或前端去重。

## 5. 与 API / 调度的衔接（已完成）

- 规则函数已接入 API：勋章由 `POST /api/badges/evaluate` 与 `GET /api/badges` 使用；
  休息提醒由 `POST /api/reminders/break-check` 与 `GET /api/reminders/today` 使用；
- 连续 7 日勋章由云函数②判定、后端落库：定时触发器与手工触发共用
  `/api/internal/badges/scan`，同一连续周期重复触发只颁一次（`INSERT IGNORE` 幂等）；
- 管理员修改勋章门槛（`required_days`）后立即按新门槛补发：
  `backend/app/admin.py` 在规则提交后调用 `scheduled.run_scan`，与定时/手工同一套判定；
- 阈值可配置：勋章门槛默认 7 天（1–365，管理员可改），休息提醒阈值默认 180 分钟；
- 详见 `docs/badges.md`、`docs/reminders.md`、`docs/cloud-daily-scan.md`。

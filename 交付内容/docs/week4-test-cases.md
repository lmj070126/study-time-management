# 第 4 周测试用例集与并发专项（T4.3）

本文对应计划 T4.3 的两项交付：

1. **不少于 10 组输入与期望输出**，逐条对应需求文档的硬性数字；
2. **并发与幂等专项**：双击结束、两段专注同时结束、定时与手工同时触发、断网/云超时降级；
3. 失败项的**修复前后对比**。

所有用例都有对应的自动化脚本，可直接重跑；「输入」列写的是可复现的最小数据构造。

> **实际执行结果见 `docs/test-execution-record.md`**（2026-12-15：后端 Ran 156 tests OK / skipped 1，
> 演示隔离 opt-in 1 条 OK，三端 e2e 32 项全过；原始日志在 `docs/execution-logs/`）。

## 一、验收用例表（26 组）

| # | 场景 | 输入 / 操作 | 期望输出 | 自动化位置 |
|---|---|---|---|---|
| 1 | 两段数学合并 | 同一天数学 25 分钟 + 数学 25 分钟 | 数学合计 50 分钟 | `test_week2_regression.py` |
| 2 | 单科目占比 | 只有数学 181 分钟 | 数学占比 100% | `test_week2_regression.py`、`test_subject_ratio_metrics.py` |
| 3 | 占比拆分 | 数学 60 + 英语 40 分钟 | 数学 60%、英语 40% | `test_week2_regression.py` |
| 4 | 周报差值（正） | 本周 120，上周 100 | 差值 +20，趋势 up | `test_weekly_report.py` |
| 5 | 周报差值（负） | 本周 80，上周 100 | 差值 −20，趋势 down | `test_weekly_report.py` |
| 6 | 休息提醒边界 | 当日累计 179 / 180 / 181 分钟 | 仅 180 时提示一次，之后静默 | `test_badge_reminder_rules.py`、`test_reminder_api.py` |
| 7 | 连续 7 日勋章 | 连续 7 个自然日每日 ≥1 条记录 | 颁发 1 条勋章 | `test_scheduled_scan.py` |
| 8 | 断签重算 | 第 4 个自然日无记录 | 从第 5 天重新计数，不补发 | `test_badge_reminder_rules.py` |
| 9 | 小班保护 4 人 | 4 人班班主任查看 | 整段静默，响应无任何分钟字段 | `test_class_summary.py`、`e2e/teacher-pages.mjs` |
| 10 | 5 人以上仅汇总 | 6 人班、带 `include_details` 等参数 | 仅汇总，改参数响应完全相同 | `test_class_summary.py` |
| 11 | 下周预估 | 最近 4 个完整周 100 / 120 / 80 / 100 | 预估 100 | `test_forecast.py`、`e2e/student-pages.mjs` |
| 12 | 本周不计入预估 | 上述数据 + 本周已有 300 分钟 | 预估仍为 100 | `test_forecast.py` |
| 13 | 预估四舍五入 | 100 / 120 / 81 / 101（均值 100.5） | 101（half-up，不是银行家舍入） | `test_forecast.py` |
| 14 | 周报仅本人 | 同班他人有 999 分钟记录 | 本周/上周只统计本人 | `test_week2_regression.py` |
| 15 | 导出与页面一致 | 下载 CSV | 4 周分钟、预估值、差值逐项与页面相同 | `test_weekly_export.py`、`e2e/student-pages.mjs` |
| 16 | 4 人班也能导出 | `demo4_s01` 下载本人周报 | 200 + 本人数据 | `test_weekly_export.py` |
| 17 | 定时与手工一致（串行） | 同一数据下先 timer 后 manual（dry_run） | digest / scan_id / window 相同 | `test_scheduled_scan.py` |
| 18 | 重复触发只一条（串行） | 连扫两次 | 第 2 次 `inserted=0`，库中仍 1 条 | `test_scheduled_scan.py` |
| 19 | **定时与手工同时触发** | 两个线程同时扫描（timer + manual） | 都 200；库中 1 条；两次 `inserted` 之和 = 1 | `test_week4_concurrency.py::test_01` |
| 20 | **扫描云函数超时** | 替身 mode=slow（延迟 6 秒，后端超时 5 秒） | 503「扫描暂不可用」，不写库 | `test_week4_concurrency.py::test_02` |
| 21 | **占比云函数超时** | 替身 mode=slow（延迟 6 秒，后端超时 3 秒） | 503「统计暂不可用」 | `test_week4_concurrency.py::test_03` |
| 22 | **两个学生同时结束专注** | 两个学生各自会话，并发调用 complete | 都 200，各写 1 条记录 | `test_week4_concurrency.py::test_04` |
| 23 | **同一学生第二个活跃会话** | 会话进行中再次 start | 409「An active session already exists」 | `test_week4_concurrency.py::test_05` |
| 24 | 双击结束同一会话 | 同一会话并发两次 complete | 都 200，一条记录，其中一次 `already_completed=true` | `test_focus_concurrency.py` |
| 25 | 连续天数日期边界（第 3 周补修） | 跨月 12-29→1-4；今天无记录从昨天数；门槛 10；连续 10 天 | 边界/起点正确；同一连续期只发 1 条 | `test_week3_date_and_chain.py` |
| 26 | 演示模式默认关闭（T1.5） | `FOCUS_DEMO_MODE=false` 时 start 带 `test_mode=true` | 403「演示模式未启用」，不创建会话 | `test_week4_concurrency.py::test_07` |
| 27 | 10 秒演示不写记录（T1.5，opt-in） | `FOCUS_DEMO_MODE=true`，10 秒完成演示会话 | `minutes=0, is_test=true`，`study_records` 不变；重复提交不补写 | `test_focus_demo_isolation.py` |
| 28 | 每日定时回调链路（第 3 周补修） | TIMER 事件（不带 records）且配置 `CALLBACK_URL` | 函数② 回调后端 `/api/internal/badges/scan`；未配置时 `dispatch.status=skipped` | `cloud/daily_scan/verify_cloud.py`、`docs/week3-fixes-evidence.md` |

> 关于「两段专注同时结束」：同一学生在任意时刻只允许一个活跃会话（`focus.py` 的 start 用行锁 + 状态检查），
> 因此“同一学生两段同时结束”在当前架构下不可达；第 22、23 组分别覆盖「两个学生并发结束」与
> 「第二个会话被拒」，把这条边界用测试固定下来。

## 二、并发专项发现的失败项与修复

### 失败现象

第 19 组（定时与手工同时触发）最初失败：两个并发请求的体积下，数据库里**确实只有 1 条勋章**，
但两个响应都报告 `summary.inserted = 1`，即计数虚报。重复 8 次全部复现。

```
修复前：run0..run7  inserted=[1, 1] sum=2 rows=1   ← 8/8 不一致
```

### 根因

`backend/app/scheduled.py::_persist` 用的是：

```sql
INSERT INTO user_badges (...) VALUES (...)
ON DUPLICATE KEY UPDATE id = id
```

并发时第二个请求会走到 duplicate 分支，而 MySQL 对 `UPDATE id = id`（把行更新为当前值）
的 affected-rows 在并发场景下并不稳定返回 0，PyMySQL 侧读到的 `rowcount` 可能是 1，
于是 `inserted` 被多计一次。数据本身是对的（唯一键兜底），但接口返回值会说谎。

### 修复

改为 `INSERT IGNORE`，rowcount 语义明确：**1 = 真正插入，0 = 唯一键冲突被忽略**。

```sql
INSERT IGNORE INTO user_badges
    (student_id, badge_rule_id, streak_start_date, streak_end_date)
VALUES (:uid, :rid, :start, :end)
```

### 修复后

```
修复后：run0..run7  inserted=[1, 0] sum=1 rows=1   ← 8/8 一致
```

`tests/test_week4_concurrency.py::test_01` 现在断言「两次 inserted 之和 = 1」且「库中 1 条」，
连续重跑 4 次稳定通过；`test_scheduled_scan.py` 的串行幂等用例也继续通过。

## 三、运行方式

```powershell
# 前置：MySQL、API 8000、替身 9101/9102 都在运行
$env:DEMO_PASSWORD = "<演示密码>"

# 全部后端测试（含本文件新增的并发专项与演示隔离）
$env:DEMO_PASSWORD = "<演示密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v

# 只跑并发专项（约 75 秒，其中 65 秒是等专注计划分钟）
.\.venv\Scripts\python.exe -m unittest tests.test_week4_concurrency -v

# 演示隔离（opt-in）：先把 backend/.env 的 FOCUS_DEMO_MODE 设为 true 并重启 API
$env:RUN_LIVE_FOCUS_DEMO_TEST = "1"
.\.venv\Scripts\python.exe -m unittest tests.test_focus_demo_isolation -v
```

## 四、环境注意事项（演示前必做）

1. **重跑 seed 会整批平移记录日期**：种子按“运行当天”回溯生成，重跑后同一学生的连续区间
   起点会变（例如 12-01~12-07 → 12-02~12-08），旧勋章不会自动失效，
   `user_badges` 里可能同时存在两个起点的记录。演示前重跑 `seed_demo.py` 之后，
   建议把 `user_badges` 里 DEMO 学生的旧行清掉，保证勋章列表只有一条。
2. **测试会写记录**：并发专项与页面自动化都会向 `study_records` 写「本周」数据，
   演示前务必重跑 seed 复位，否则本周分钟与差值对不上验收表。
3. **替身 mode 文件**：用例结束时会把 `cloud/*/mode.txt` 复位为 `ok`；
   若中途异常中断，请手工确认两个 mode.txt 内容为 `ok`，否则占比/扫描会一直降级。

# 测试与执行记录（2026-12-15）

对应交付要求：**补齐至少 10 组测试与执行记录**（输入 / 预期 / 实际结果 / 证据）。
本记录为 2026-12-15 在最新 `main`（`e271175`）上实际执行的原始结果；原始日志见
`docs/execution-logs/`。

## 一、执行概要

| 项 | 内容 |
|---|---|
| 基线 | `main` @ `e271175`（2026-12-15 拉取的最新 main，含队友 PR #24–#28） |
| 工作分支 | `fix/readme-and-test-record` |
| 执行日期 | 2026-12-15 |
| 操作系统 | Windows 11 |
| 运行时 | Python 3.14、MySQL 8.0.46、Node.js 26.14 |
| 后端模式 | `CLOUD_MODE=stub`（本地替身 9101 / 9102 运行中）；`FOCUS_DEMO_MODE=false`（默认） |
| 演示数据 | `scripts/seed_demo.py` 按当天（12-15）复位：4 个完整周 100/120/80/100、`demo6_s03` 连续 7 天、今日记录 3 条 |
| 本轮改动 | README 启动命令与环境变量更新；`tests/test_week4_concurrency.py::test_07` 适配 T1.5 演示模式隔离；新增本记录与执行日志 |

### 结果汇总

| 套件 | 命令 | 结果 | 耗时 | 原始日志 |
|---|---|---|---|---|
| 后端全量 | `python -m unittest discover -s tests -t .` | **Ran 156 tests — OK (skipped=1)** | 207.4 s | `execution-logs/2026-12-15-backend-full.log` |
| 并发 / 演示默认禁用 | `python -m unittest tests.test_week4_concurrency` | **Ran 7 tests — OK** | 73.6 s | `execution-logs/2026-12-15-backend-week4-concurrency.log` |
| 演示隔离（opt-in） | `RUN_LIVE_FOCUS_DEMO_TEST=1 python -m unittest tests.test_focus_demo_isolation -v` | **Ran 1 test — OK** | 11.7 s | `execution-logs/2026-12-15-backend-demo-isolation-optin.log` |
| 页面 e2e · 学生端 | `npm run e2e:student` | **14 项全部通过** | — | `execution-logs/2026-12-15-e2e-student.log` |
| 页面 e2e · 班主任端 | `npm run e2e:teacher` | **11 项全部通过** | — | `execution-logs/2026-12-15-e2e-teacher.log` |
| 页面 e2e · 管理员端 | `npm run e2e:admin` | **7 项全部通过** | — | `execution-logs/2026-12-15-e2e-admin.log` |

> 全量中的 `skipped=1` 是 opt-in 的 `tests/test_focus_demo_isolation.py`（需要
> `FOCUS_DEMO_MODE=true` + `RUN_LIVE_FOCUS_DEMO_TEST=1` 才执行）；开启演示模式后单独执行
> 结果为 **OK（11.682 s）**，见第四节。

## 二、功能与边界测试执行记录（18 组）

| # | 场景 | 输入 / 操作 | 预期 | 实际结果 | 测试证据 |
|---|---|---|---|---|---|
| 1 | 两段数学合并 | 同一天数学 25 分钟 + 数学 25 分钟 | 数学合计 50 分钟 | 通过：合计 50 分钟 | `test_week2_regression.py` |
| 2 | 单科目占比 | 只有数学 | 数学占比 100% | 通过：100% | `test_subject_ratio_metrics.py`、`test_week2_regression.py` |
| 3 | 多科目占比 | 数学 + 英语 + 其它科目拆分 | 各科目占比之和 100%，拆分正确 | 通过 | `test_subject_ratio_metrics.py` |
| 4 | 周报差值（正 / 负） | 本周 120 / 上周 100；本周 80 / 上周 100 | 差值 +20（up）/ −20（down） | 通过：符号与数值自洽 | `test_weekly_report.py`、e2e 学生端 |
| 5 | 休息提醒边界 | 当日累计 179 / 180 / 181 分钟 | 仅 180 触发一次；之后静默 | 通过：179 否、180 是、181 不再提示 | `test_badge_reminder_rules.py`、`test_reminder_api.py` |
| 6 | 连续 7 日勋章 | 连续 7 个自然日每日 ≥1 条记录 | 颁发 1 条勋章 | 通过：1 条 | `test_scheduled_scan.py` |
| 7 | 断签重算 | 中间缺 1 天 | 从断签后重新计数，不补发旧连续期 | 通过 | `test_badge_reminder_rules.py` |
| 8 | 连续天数日期边界（T3.1 补修） | 跨月 12-29→1-4；今天无记录从昨天数；门槛 10；连续 10 天在 7 天门槛下只发 1 条 | 连续天数/起点正确；不重复颁 | 通过（10 条） | `test_week3_date_and_chain.py` |
| 9 | 小班保护 4 人 | 4 人班班主任查看汇总 | 整段静默，无任何分钟字段 | 通过：静默无分钟 | `test_class_summary.py`、e2e 班主任端 |
| 10 | 6 人班仅汇总 | 6 人班携带 `include_details` 等参数 | 仅汇总，改参数响应完全相同 | 通过 | `test_class_summary.py` |
| 11 | 下周预估 | 最近 4 个完整周 100 / 120 / 80 / 100 | 预估 100 | 通过：100 | `test_forecast.py`、e2e 学生端 |
| 12 | 预估范围与四舍五入 | 本周已有分钟；100/120/81/101（均值 100.5） | 本周不计入；100.5 → 101（half-up） | 通过 | `test_forecast.py` |
| 13 | 周报仅本人 | 同班他人有记录 | 只统计本人 | 通过 | `test_week2_regression.py`、`test_weekly_report.py` |
| 14 | 导出与页面一致 | 下载 CSV / Excel | 4 周分钟、预估、差值逐项一致 | 通过（e2e 导出 Excel 6179 字节，与页面预估一致） | `test_weekly_export.py`、e2e 学生端 |
| 15 | 4 人班学生导出 | `demo4_s01` 导出本人周报 | 200 + 本人数据 | 通过 | `test_weekly_export.py` |
| 16 | 管理员改门槛后补发 | 清空勋章后把门槛改 5，连续 7 天学生应达标 | 补发扫描 `inserted ≥ 1`；学生端 `required_days=5` | 通过 | `test_badge_rule_scan.py` |
| 17 | 长期任务 | 创建长期任务并完成 2 次专注 | `focus_count=2`，状态可继续更新 | 通过 | `test_long_term_tasks.py` |
| 18 | 权限与越权矩阵 | 27 行 × 4 角色 = 108 次请求 | 越权全部 403，不泄露数据 | 通过（108/108） | `test_permission_matrix.py`、`test_teacher_console.py` |

## 三、并发与幂等专项执行记录

| # | 场景 | 输入 / 操作 | 预期 | 实际结果 | 测试证据 |
|---|---|---|---|---|---|
| 19 | 定时与手工一致（串行） | 同一数据先 `timer` 后 `manual`（dry-run） | `scan_id` / `digest` / 窗口相同 | 通过：digest 相同（`032d8c78…`） | `test_scheduled_scan.py`、`test_week4_concurrency.py` |
| 20 | 重复触发只一条（串行） | 连续扫描两次 | 第 2 次 `inserted=0`，库中仍 1 条 | 通过 | `test_scheduled_scan.py` |
| 21 | 定时与手工同时触发 | 两个线程同时扫描（timer + manual） | 都 200；库中 1 条；两次 inserted 之和 = 1 | 通过 | `test_week4_concurrency.py::test_01` |
| 22 | 扫描云函数超时 | 替身 `mode=slow`（6 s，后端超时 5 s） | 503「扫描暂不可用」，不写库 | 通过 | `test_week4_concurrency.py::test_02` |
| 23 | 占比云函数超时 | 替身 `mode=slow`（6 s，后端超时 3 s） | 503「统计暂不可用」，无替代数字 | 通过 | `test_week4_concurrency.py::test_03` |
| 24 | 两个学生同时结束专注 | 各自会话并发 `complete` | 都 200，各写 1 条记录 | 通过 | `test_week4_concurrency.py::test_04` |
| 25 | 同一学生第二个活跃会话 | 会话进行中再次 `start` | 409「An active session already exists」 | 通过 | `test_week4_concurrency.py::test_05` |
| 26 | 双击结束同一会话 | 同一会话并发两次 `complete` | 都 200，一条记录，一次 `already_completed=true` | 通过（`PASS: session … -> record …, exactly once.`） | `test_focus_concurrency.py` |
| 27 | 自定义时长不休息 | `rest_minutes=0` | 允许创建会话 | 通过 | `test_week4_concurrency.py::test_06` |

## 四、10 秒演示模式隔离（T1.5）执行记录

| # | 场景 | 输入 / 操作 | 预期 | 实际结果 | 证据 |
|---|---|---|---|---|---|
| 28 | 演示模式默认关闭 | `FOCUS_DEMO_MODE=false` 时 `start` 带 `test_mode=true` | **403「演示模式未启用」**，不创建会话 | 通过：403 `{"detail":"演示模式未启用"}` | `test_week4_concurrency.py::test_07` |
| 29 | 开启后 10 秒完成 | `FOCUS_DEMO_MODE=true`，`planned_minutes=25` + `test_mode=true`；10 秒后 `complete` | 返回 200，`minutes=0, is_test=true, already_completed=false` | 通过（`Ran 1 test in 11.682s — OK`） | `test_focus_demo_isolation.py`（opt-in） |
| 30 | 演示重复提交 | 同一演示会话再次 `complete`（自评 1） | 200，`already_completed=true, minutes=0`，不补写记录 | 通过 | 同上 |
| 31 | 演示不产生学习记录 | 对比演示前后 `GET /api/focus/records` | 记录 id 集合不变、无本次会话记录 | 通过 | 同上 |
| 32 | 未到 10 秒提前提交 | 演示会话 10 秒内 `complete` | 409 Conflict | 通过 | 同上 |

> 开启方式（仅演示数据库）：`backend/.env` 设 `FOCUS_DEMO_MODE=true` 并重启 API；
> 页面显示演示开关还需 `frontend/.env.local` 设 `VITE_FOCUS_DEMO_MODE=true` 并重启 Vite。
> 演示会话不计入统计、勋章与 180 分钟提醒。

## 五、页面自动化（e2e）执行记录

| 套件 | 项数 | 结果 | 关键断言 |
|---|---|---|---|
| `npm run e2e:student` | 14 | 全部通过 | 登录 → 总览；专注页推荐模式（25+5）与自定义（1–120）；周报仅本人；差值自洽（20 − 50 = −30）；下周预估 13 分钟 = 4 周 [0,0,0,50] 平均；导出 Excel 6179 字节；云端占比渲染；云函数不可用时提示「统计暂不可用」；恢复 ok 后正常；控制台无 error |
| `npm run e2e:teacher` | 11 | 全部通过 | 汇总卡 4 张；科目构成；匿名榜（学生#编号，无用户名）；名单 6 人且无分钟；切「上周」刷新；4 人班整页静默 + 名单 4 人；控制台无 error |
| `npm run e2e:admin` | 7 | 全部通过 | 管理员登录；侧边栏角色；科目维护 6 行；勋章规则 7 天输入框；无补记入口；控制台无 error |

## 六、本轮失败与修复记录

| 时间 | 现象 | 原因 | 处理 | 结果 |
|---|---|---|---|---|
| 首次全量 | `test_week4_concurrency.py::test_07_test_mode_completes_in_ten_seconds` 失败：`AssertionError: 403 != 201 {'detail': '演示模式未启用'}` | 该用例是旧行为（演示模式默认可用、10 秒完成并按 25 分钟记账）；队友 T1.5 已改为**默认禁用、不写记录** | `test_07` 改为断言默认 403「演示模式未启用」；开启后的 10 秒隔离由 `test_focus_demo_isolation.py`（opt-in）覆盖 | 重跑全量 **OK (skipped=1)**；专项 7 条 OK；opt-in 1 条 OK |

除此之外本轮全量无其它失败。

## 七、复现步骤

```powershell
# 1. 依赖与环境见 README（CLOUD_MODE=stub，替身 9101/9102 运行中，FOCUS_DEMO_MODE 保持默认关闭）
# 2. 复位演示数据（当天）
.\scripts\reset_demo_min.ps1

# 3. 后端全量
$env:DEMO_PASSWORD = "<种子密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .

# 4. 并发专项
.\.venv\Scripts\python.exe -m unittest tests.test_week4_concurrency

# 5. 演示隔离（opt-in）：先把 backend/.env 的 FOCUS_DEMO_MODE 设为 true 并重启 API
$env:RUN_LIVE_FOCUS_DEMO_TEST = "1"
.\.venv\Scripts\python.exe -m unittest tests.test_focus_demo_isolation -v
# 跑完改回 FOCUS_DEMO_MODE=false 并重启 API

# 6. 页面 e2e（需要 npm run dev 运行）
cd frontend
$env:E2E_PASSWORD = "<种子密码>"; $env:E2E_CHANNEL = "msedge"
npm run e2e:student; npm run e2e:teacher; npm run e2e:admin
```

## 八、备注

- 测试会写入测试数据（`[TEST]`/`[CHECK]` 任务、记录、勋章等）；跑完演示前请用
  `scripts/reset_demo_min.ps1`（最小化，不动正常数据）或 `scripts/reset_demo.ps1`（彻底）复位。
- 本次执行后已复位到演示状态：4 个 `[DEMO]` 任务、`demo6_s03` 勋章 1 条、今日记录 3 条。
- 原始日志存档：`docs/execution-logs/`（后端全量、并发专项、演示隔离 opt-in、三端 e2e）。

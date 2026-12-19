# 第 2 周联调回归与第 1 批测试用例（T2.6）

## 三条链路

| 链路 | 入口 | 依赖 |
|---|---|---|
| 科目占比 | `GET /api/analytics/subject-ratio` | 云函数（本地由 9101 替身模拟） |
| 周报差值 | `GET /api/analytics/weekly-report` | MySQL 记录 |
| 休息提醒 | `POST /api/reminders/break-check` | MySQL 记录 + `daily_reminders` 标记 |

## 第 1 批测试用例（4 组）

自动化实现：`tests/test_week2_regression.py`，9 条用例，全部走真实 HTTP 与真实数据库，
数据在用例内构造、前后各清一次，不依赖执行顺序，也不污染种子数据。

### 组 1　科目占比

| 编号 | 输入 | 期望 | 实测 |
|---|---|---|---|
| R1-1 | 今天两条数学记录 25 + 25 分钟 | 合并为 1 个科目，50 分钟，占比 100% | 通过（`total_minutes=50`，`subjects` 长度 1，`ratio=100.0`，`source=cloud`） |
| R1-2 | 数学 60 + 英语 40 分钟 | 数学 60%、英语 40%，按分钟降序 | 通过（60.0 / 40.0，数学在前） |
| R1-3 | 占比总和与周报本周分钟同源 | 两者对同一批记录给出相同总分钟 | 通过（45 + 15 → 均为 60） |

### 组 2　周报差值

| 编号 | 输入 | 期望 | 实测 |
|---|---|---|---|
| R2-1 | 本周 120 / 上周 100 | `diff=+20`，`trend=up` | 通过（20，20.0%，up） |
| R2-2 | 本周 80 / 上周 100 | `diff=-20`，`trend=down`，负号正确 | 通过（-20，-20.0%，down） |

### 组 3　休息提醒

| 编号 | 输入 | 期望 | 实测 |
|---|---|---|---|
| R3-1 | 当日累计 179 分钟 | 不提示 | 通过（`should_remind=false`，`minutes_today=179`） |
| R3-2 | 补到 180 分钟 | 提示一次 | 通过（`should_remind=true`） |
| R3-3 | 继续到 181 分钟 | 不再提示 | 通过（`false`，`already_reminded=true`） |
| R3-4 | 181 分钟时查状态 | 已提示、剩余 0 | 通过（`remaining_minutes=0`） |

### 组 4　降级与边界

| 编号 | 输入 | 期望 | 实测 |
|---|---|---|---|
| R4-1 | 云函数处于 error 模式 | 503 + `统计暂不可用`，响应体不含任何分钟数字 | 通过（断言 `"50"` 不出现在响应 JSON 中） |
| R4-2 | 教师访问四个第 2 周接口 | 全部 403 | 通过（占比、周报、勋章、提醒） |
| R4-3 | 同班同学当周有 999 分钟记录 | 本人周报只含自己的 30 分钟 | 通过（`current_week=30`，`sessions=1`，`scope=self`） |

## 第 2 批测试用例（前端页面自动化）

自动化实现：`frontend/e2e/student-pages.mjs`（Playwright 1.49.1 + Chromium 131，headless），
11 项检查，直接操作真实页面与真实后端，不 mock 接口。

| 编号 | 场景 | 期望 | 实测 |
|---|---|---|---|
| E-1 | `demo6_s03` 登录 | 进入 `#/student/overview` | 通过 |
| E-2 | 侧边导航 | 存在「学习周报」入口 | 通过 |
| E-3 | 周报页顶部声明 | 含「仅本人数据」 | 通过 |
| E-4 | 三个数字 | 页面差值 = 本周 − 上周 | 通过（30 − 50 = −20） |
| E-5 | 差值符号 | 负数带 `-`，正数带 `+` | 通过（`-20 分钟`） |
| E-6 | 占比区正常态 | 不是降级文案 | 通过 |
| E-7 | 分析页 | 出现本周/上周对比条 | 通过 |
| E-8 | 分析页占比与勋章 | 标注「云端计算」、有勋章区块 | 通过 |
| E-9 | 云函数 error 模式后刷新 | 只显示「统计暂不可用」，占比区内无任何分钟/百分比数字 | 通过（截图 `weekly-degraded.png`） |
| E-10 | 恢复 ok 模式后刷新 | 占比正常返回 | 通过 |
| E-11 | 控制台 | 无非预期 error（降级窗口的 503 属预期，不计入） | 通过 |

运行方式（dev server 5173、API 8000、替身 9101 需在监听）：

```powershell
cd frontend
$env:E2E_PASSWORD = "<demo 账号密码>"
npm run e2e
```

脚本会自行把 `cloud/subject_ratio/mode.txt` 切到 `error` 再切回 `ok`，结束时必定还原；
三张截图写在 `frontend/e2e/artifacts/`（已 gitignore）。

## 运行方式

```powershell
# 前置：MySQL、FastAPI(8000)、云函数替身(9101) 均在运行
$env:DEMO_PASSWORD = "<demo 账号密码>"
.\.venv\Scripts\python.exe -m unittest tests.test_week2_regression -v
```

全量回归（含历史用例与两个慢测试）：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

## 本次回归中发现并修掉的问题

1. **测试无法无人值守运行**：`tests/test_auth_integration.py` 与
   `tests/test_focus_integration.py` 里的 `getpass()` 没有环境变量兜底，
   用 `unittest discover` 一跑就卡在等待键盘输入，看起来像"死机"。
   已改为 `os.getenv("DEMO_PASSWORD") or getpass(...)`，保留交互用法，
   但 CI 与无人值守可以跑通。
2. **`tests/` 不是包**：`discover -s tests -t .` 报 "Start directory is not importable"。
   已补 `tests/__init__.py`。
3. **MySQL 掉线连带 API 挂掉**：主机重启后 `mysqld` 不会自启，API 也随之退出。
   回归前需先拉起 MySQL，再拉 API 与替身（顺序不能反）。

## 全量回归结果（2026-12-03）

`Ran 71 tests in 129.592s — OK`

覆盖：口径纯函数、勋章规则、提醒规则、周窗口、占比云端契约、并发双击、登录与角色矩阵、
一分钟专注全流程、第 2 周三链路端到端。慢测试两条（65 秒、62 秒）占绝大部分耗时。

## 未做

- 定时触发与手工触发的一致性（第 3 周 T3.1 有了定时器才有对象）；
- 真实 FunctionGraph 上的时延与免费额度取证（需要云端账号，见 `docs/cloud-deploy.md` 第 5 节）；
- 移动端窄屏下的截图比对（当前 e2e 只跑 1280×900 桌面视口）。

# 第 2 周（M2）验收记录

日期：2026-12-03　范围：T2.1–T2.6　计划工作量：10 人·日

## 1. M2 五条标准逐条对账

| # | 标准原文 | 结论 | 证据 |
|---|---|---|---|
| 1 | 科目时长占比由云函数返回，且与本地统计一致；50 分钟与 100% 两例通过 | **通过（替身承载契约）**，真实云端待部署 | `verify_cloud.py --stub` 三例全 PASS（50 分钟/100%、60%/40%、空周）；`tests/test_week2_regression.py` R1-1/R1-2；接口实测 200 / 45 ms，返回英语 50 分钟 98.04%、数学 1 分钟 1.96% |
| 2 | 周报本周与上周差值正负号、数值正确 | **通过** | R2-1（+20，up）、R2-2（−20，down）；页面实测 30 − 50 = −20，显示 `-20 分钟`、`相对变化 -40%`；单测 `test_weekly_report.py` 10 条 |
| 3 | 连续 7 个自然日每日 ≥1 条记录颁 1 次；断签后从新起点重算、不补发 | **通过** | `test_badge_reminder_rules.py` 19 条（含断签重算、今天无记录记 0）；`test_badge_api.py` 4 条；实测 `demo6_s03` 补今日记录后 `awarded=true, streak_days=8, streak_start_date=2026-11-25`，重复判定 `false`，并发一真一假库里仍 1 行 |
| 4 | 当日累计跨过 180 分钟时只提示一次，刷新不重复 | **通过** | R3-1/2/3/4（179 / 180 / 181 / 状态剩余 0）；`test_reminder_api.py` 5 条；页面实测首次跨阈值弹「今天累计学习 182 分钟…」，同日第二次（183 分钟）不再弹 |
| 5 | 云调用处于免费额度内，仓库不含任何密钥 | **部分通过**：密钥侧已查证，额度侧缺真实调用 | 见第 4 节与第 5 节 |

5 条里 4 条通过，第 5 条卡在"没有华为云 AK/SK，无法产生真实调用记录"。

## 2. 交付物

**后端**

- `backend/app/analytics_metrics.py`：`subject_totals`、`minutes_by_local_day`、
  `current_streak`、`badge_decision`、`reminder_decision`、`week_window`、`build_weekly_report`
- `backend/app/cloud_client.py`：`invoke_subject_ratio` + `CloudUnavailable`（3 秒超时）
- `backend/app/analytics.py`：`/subject-ratio`（云端优先、失败整体 503）、`/weekly-report`
- `backend/app/badges.py`：`POST /api/badges/evaluate`、`GET /api/badges`
- `backend/app/reminders.py`：`POST /api/reminders/break-check`、`GET /api/reminders/today`
- `backend/app/focus.py`：`_record()` 加 `FOR UPDATE`，修掉并发完成时的假 409

**云函数**

- `cloud/subject_ratio/index.py`：占比函数本体（纯函数，无第三方依赖）
- `cloud/subject_ratio/local_stub.py`：四模式替身（ok / slow / error / badjson）
- `cloud/subject_ratio/deploy.py`：一键部署（存在则更新代码，不存在则创建）
- `cloud/subject_ratio/verify_cloud.py`：部署后契约自检与三例比对

**前端**

- `StudentWeeklyReport.vue`：周报页（本周/上周/差值、云端占比、降级文案）
- `StudentAnalytics.vue`：本周对比条、只读云端占比、勋章区块
- `StudentFocus.vue`：跨 180 分钟后弹休息横幅
- `StudentWorkspace.vue`：新增「学习周报」导航与路由
- `frontend/e2e/student-pages.mjs`：11 项页面自动化检查

**文档**：`docs/stats-rules.md`、`docs/cloud-subject-ratio.md`、`docs/cloud-deploy.md`、
`docs/badges.md`、`docs/reminders.md`、`docs/weekly-report.md`、`docs/week2-test-cases.md`。

## 3. 验证结果

| 验证方式 | 命令 | 结果 |
|---|---|---|
| 后端全量回归 | `.venv\Scripts\python.exe -m unittest discover -s tests -t .` | `Ran 71 tests in 129.592s — OK` |
| 部署工具 dry-run | `python cloud\subject_ratio\deploy.py --dry-run` | 打包 980 字节，本地冒烟 50 分钟/100% |
| 云端契约自检（替身） | `python cloud\subject_ratio\verify_cloud.py --stub --runs 5` | 三例全 PASS，时延中位 16 ms |
| 前端页面自动化 | `npm run e2e` | 11 项全通过，控制台无 error |
| 前端构建 | `npm run build` | 81 modules，170.18 kB |

回归过程中修掉的问题：

1. 并发双击完成专注时误报 409（`_record()` 用快照读看不到刚提交的记录）→ 加 `FOR UPDATE`；
2. `getpass()` 无环境变量兜底导致 `unittest discover` 卡死 → 改为 env 优先；
3. `tests/` 缺 `__init__.py` 导致 discover 不可导入 → 补上；
4. 替身被"按路径杀 python 进程"误杀导致正常分支也 503 → 改为按端口查 PID；
5. 降级时占比面板标题仍显示本周总分钟，与"降级不给数字"自相矛盾 → 改为只在正常态显示。

## 4. 密钥检查

- 被 git 跟踪的 env 文件只有 `backend/.env.example`，内容全是占位符；
- `.gitignore` 首行 `.env`，实际 `.env` 未被跟踪；
- `auth.py` 从 `os.getenv("JWT_SECRET")` 读取并校验长度 ≥32，无硬编码；
- 全仓扫描 `AK`、`SK`、`password`、`secret` 关键字，两条 `git log -S` 命中均为误报；
- 测试与文档中的 demo 口令已统一替换为 `<demo 账号密码>` 占位；
- 结论另存 `D:\desktop\密钥扫描记录_2026-12-01.md`。

## 5. 仍然缺的一项

**真实 FunctionGraph 部署**。本机没有华为云凭证（无 CLI、无 `~/.huaweicloud`、
`cloud_config.json` 为空对象、仓库无 `credentials.csv`），因此：

- `deploy.py` 只跑过 dry-run，没有真实函数被创建或更新；
- 没有一份属于本系统的云函数调用日志与执行时长；
- 费用中心的当期消费截图无法提供。

补齐的条件已经就绪，只差凭证：见 `docs/cloud-deploy.md` 第 2 至 7 节，
填三个环境变量、执行一次 `deploy.py`、再跑一次 `verify_cloud.py` 即可闭环。

在补齐之前，第 5 条只能记为"待部署验证"，不能记为通过。

## 6. 与第 1 周的衔接

- 第 1 周的 hello 探针（`cloud/functiongraph_hello/`）只证明链路通，不接业务；
  第 2 周的 `subject_ratio` 是第一个接真实业务的云函数。
- 第 1 周的数据库、JWT、专注计时链路在本次回归中全部复跑通过，没有回退。

## 7. 下一步（第 3 周）

- T3.1 定时触发：周报汇总与提醒扫描改由定时器驱动，届时才需要区分定时与手工调用；
- T3.2 教师端聚合视图：班级维度统计，需处理"4 人班不显示个人分钟"的隐私阈值；
- T3.3 导出：周报与统计导出，前端导出按钮本轮故意未做。

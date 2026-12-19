> 本文件是**开发过程交接记录**：第 1–4 周的任务进度、新增接口、提交与合并记录、
> 测试数字、已知缺口和交接注意。
>
> 面向使用者的交付说明（环境、依赖、初始化数据、启动命令、演示账号、视频位置）
> 见仓库根目录 `README.md`。

---
# 智学时光 · 学生学习时间管理与效率分析系统

记录专注学习时长，按科目与周维度做统计分析，并对连续学习与用眼休息给出提醒。

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Vue 3 + Vite + Pinia，开发端口 5173 |
| 后端 | FastAPI + uvicorn，开发端口 8000 |
| 数据库 | MySQL 8.0（CHECK 约束依赖 8.0.16+） |
| 云函数 | 华为云 FunctionGraph，Python 3.9，区域 cn-north-4 |
| 测试 | 后端 unittest；前端 Playwright（headless Chromium） |

## 目录

```
backend/     FastAPI 应用（app/：鉴权、任务、专注、统计、勋章、提醒、云调用）
cloud/       FunctionGraph 函数源码与本地替身、部署与自检脚本
frontend/    Vue 3 单页应用（src/components 按角色分组件，e2e 为页面自动化）
scripts/     建库脚本与种子数据
tests/       后端测试（真实 HTTP + 真实数据库）
docs/        各模块规则、接口契约、验收记录
```

## 本地启动顺序

顺序不能反：库没起，API 会退出；API 没起，前端代理全 502。

1. 启动 MySQL（Windows 便携版示例）

   ```powershell
   Start-Process "D:\mysql8\mysql-8.0.44-winx64\bin\mysqld.exe" `
     -ArgumentList "--defaults-file=D:\mysql8\my.ini" -WindowStyle Hidden
   ```

2. 建库建表、灌种子数据

   ```powershell
   mysql -h 127.0.0.1 -P 3306 -u root --skip-password < scripts/schema.sql
   .\.venv\Scripts\python.exe scripts\seed_demo.py
   ```

3. 准备 `backend/.env`（从 `backend/.env.example` 复制，密码与 JWT 密钥自己填，该文件已被 gitignore）

4. 启动 API

   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

5. 启动云函数替身（本地开发用，模拟 FunctionGraph）

   ```powershell
   .\.venv\Scripts\python.exe cloud\subject_ratio\local_stub.py --port 9101
   ```

   `backend/.env` 中 `CLOUD_FUNCTION_URL=http://127.0.0.1:9101/`。
   替身行为由 `cloud/subject_ratio/mode.txt` 逐请求决定：`ok` / `slow`（6 秒超时）/ `error` / `badjson`。

6. 启动前端

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

   打开 http://127.0.0.1:5173/ ，用种子学生账号登录。

## 第 1 周已交付

数据库九表结构与约束、JWT 登录与角色矩阵、学习任务、专注计时（开始/暂停/完成/放弃）、
学习总览、FunctionGraph 探针（`cloud/functiongraph_hello`）。

## 第 2 周新增（T2.1–T2.6）

| 任务 | 内容 | 主要位置 |
|---|---|---|
| T2.1 | 科目汇总、连续天数、勋章与提醒判定的纯函数 | `backend/app/analytics_metrics.py` |
| T2.2 | 科目时长占比云函数 + 云端失败降级 | `cloud/subject_ratio/`、`backend/app/cloud_client.py` |
| T2.3 | 连续 7 日勋章判定与列表 | `backend/app/badges.py` |
| T2.4 | 180 分钟休息提醒（同日只提示一次） | `backend/app/reminders.py` |
| T2.5 | 学生周报页、统计页雏形 | `frontend/src/components/StudentWeeklyReport.vue` 等 |
| T2.6 | 联调回归、并发修复、页面自动化 | `tests/`、`frontend/e2e/` |

新增接口（均需学生角色，教师访问一律 403）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/analytics/subject-ratio` | 本周科目占比，由云函数计算；云端不可用返回 `503 {"detail":"统计暂不可用"}`，不返回任何替代数字 |
| GET | `/api/analytics/weekly-report` | 本周与上周的分钟数、差值、趋势，仅本人 |
| POST | `/api/badges/evaluate` | 触发一次勋章判定 |
| GET | `/api/badges` | 已获勋章与当前进度 |
| POST | `/api/reminders/break-check` | 上报当日累计分钟，判定是否提示休息 |
| GET | `/api/reminders/today` | 今日提醒状态 |

新增页面：「学习周报」（`#/student/weekly`）、「学习分析」补齐本周对比条与勋章区块、
专注页跨 180 分钟弹休息横幅。

规则细节见 `docs/stats-rules.md`、`docs/weekly-report.md`、`docs/badges.md`、
`docs/reminders.md`、`docs/cloud-subject-ratio.md`。

## 第 3 周新增（T3.1–T3.5）

| 任务 | 内容 | 主要位置 |
|---|---|---|
| T3.1 | 函数② 每日定时扫描：云端判定连续 7 日、后端按唯一键落库；定时与手工共用同一入口 | `cloud/daily_scan/`、`backend/app/scheduled.py` |
| T3.2 | 小班保护：有效学生数 < 5 时班级视图整段静默，≥ 5 只给汇总 | `backend/app/class_analytics.py` |
| T3.3 | 班主任端：班级汇总 + 匿名时长榜（仅化名与本周分钟） | `frontend/src/components/TeacherWorkspace.vue` |
| T3.4 | 管理员端：科目维护、勋章规则维护，不提供任何代记时长入口 | `backend/app/admin.py`、`AdminWorkspace.vue` |
| T3.5 | 越权矩阵：27 行 × 4 角色 = 108 次请求，脚本生成表格 | `scripts/permission_matrix.py`、`docs/week3-permission-matrix.md` |

新增接口：

| 方法 | 路径 | 谁能用 | 说明 |
|---|---|---|---|
| POST | `/api/internal/badges/scan` | 调度令牌 | 每日扫描入口；令牌缺失 503，令牌不对 401，云端不可用 503 且不写库 |
| GET | `/api/classes` | 班主任 / 管理员 | 按角色过滤的班级清单 |
| GET | `/api/classes/{id}/summary` | 班主任（本班）/ 管理员 | 班级汇总；< 5 人整段 `suppressed` |
| GET | `/api/classes/{id}/leaderboard` | 班主任（本班）/ 管理员 | 匿名榜，只有 `rank/alias/minutes` |
| GET/POST/PATCH | `/api/admin/subjects`、`/api/admin/badge-rules` | 管理员 | 科目与勋章规则维护 |

新增页面：班主任「班级看板」（含 4 人班静默态）、管理员「基础配置」。
规则细节见 `docs/cloud-daily-scan.md`、`docs/class-privacy.md`、`docs/teacher-console.md`、
`docs/admin-console.md`，验收对账见 `docs/milestone-3-acceptance.md`。

## 第 4 周新增（T4.1 下周预估、T4.2 周报导出）

| 任务 | 内容 | 主要位置 |
|---|---|---|
| T4.1 | 下周预估：最近 4 个已结束完整周的平均分钟，四舍五入取整；只取完整周，本周进行中的分钟不计入；页面列出 4 周分钟、预估值与较上周差值 | `backend/app/analytics_metrics.py`、`backend/app/analytics.py`、`StudentWeeklyReport.vue` |
| T4.2 | 个人周报导出：CSV 与 Excel（xlsx，带列宽）两种格式，含本周/上周、4 个完整周、预估值与较上周差值，与页面同一份数据源；仅本人，4 人班学生也可下载 | `backend/app/analytics.py`、`StudentWeeklyReport.vue` |
| T4.3 | 十组以上验收用例与并发专项：定时/手工同时触发、云函数超时降级、两学生并发结束；修复并发扫描 `summary.inserted` 虚报（`ON DUPLICATE KEY UPDATE` → `INSERT IGNORE`） | `tests/test_week4_concurrency.py`、`backend/app/scheduled.py`、`docs/week4-test-cases.md` |

新增接口：

| 方法 | 路径 | 谁能用 | 说明 |
|---|---|---|---|
| GET | `/api/analytics/forecast` | 学生本人 | 4 个完整周分钟、预估值、较上周差值；教师与管理员 403 |
| GET | `/api/analytics/weekly-report/export` | 学生本人 | 下载本人周报 CSV（UTF-8 BOM）；教师与管理员 403 |

规则与实测数字见 `docs/week4-forecast.md`、`docs/week4-export.md`、`docs/week4-test-cases.md`。

## 测试

后端（需要 MySQL、API、9101 与 9102 两个替身都在运行）：

```powershell
$env:DEMO_PASSWORD = "<种子账号密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

当前结果：138 条通过，约 207 秒（含两条并发慢测试与 65 秒专注等待）。

前端页面自动化（需要 dev server 与 API）：

```powershell
cd frontend
$env:E2E_PASSWORD = "<种子账号密码>"
npm run e2e:student   # 13 项：登录、周报数字自洽、差值符号、下周预估、导出 Excel、云端占比、降级文案、控制台无异常
npm run e2e:teacher   # 9 项：班级汇总、匿名榜、无明细入口、4 人班静默
npm run e2e:admin     # 7 项：科目与勋章规则、无补记入口
```

没有 Playwright 自带 Chromium 时加 `$env:E2E_CHANNEL = "msedge"` 走系统浏览器。
截图输出到 `frontend/e2e/artifacts/`（已 gitignore）。

用例清单见 `docs/week2-test-cases.md`；越权矩阵见 `docs/week3-permission-matrix.md`。

## 云函数部署

开发期用本地替身跑通契约，真实部署需要华为云 AK/SK：

```powershell
$env:HW_AK="..."; $env:HW_SK="..."; $env:NO_PROXY="*"
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run   # 不联网，先验打包
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py             # 真实创建或更新
.\.venv\Scripts\python.exe cloud\subject_ratio\verify_cloud.py       # 契约与时延自检

# 函数②（每日定时扫描）：部署时会顺带建 TIMER 触发器
.\.venv\Scripts\python.exe cloud\daily_scan\deploy.py --dry-run
.\.venv\Scripts\python.exe cloud\daily_scan\deploy.py
.\.venv\Scripts\python.exe cloud\daily_scan\verify_cloud.py --runs 3
```

完整步骤、免费额度取证与常见报错见 `docs/cloud-deploy.md`；
函数② 与定时触发器（含 `event_type_code` 必须写 `TIMER` 这个坑）见 `docs/cloud-daily-scan.md`。

## 当前状态与已知缺口

- 第 1、2、3 周功能与第 4 周 T4.1–T4.3 已完成，后端 138 条测试、前端 29 项页面检查全部通过；
- 第 2 周验收对账见 `docs/milestone-2-acceptance.md`，第 3 周见 `docs/milestone-3-acceptance.md`；
- 合并记录：第 2 周的 7 个提交经 PR [#10](https://github.com/lmj070126/study-time-management/pull/10)
  （分支 `feat/week2-complete`，合并提交 `bb43896`）合并进 main；
  第 3 周的 5 个提交经 PR [#11](https://github.com/lmj070126/study-time-management/pull/11)
  （分支 `feat/week3`，合并提交 `bc5308a`）合并进 main，合并后 main 即第 3 周末的完整状态；
- 两个云函数都已真实部署到 FunctionGraph（`study-time-subject-ratio` 与 `study-time-daily-scan`），
  每日 01:00 的 TIMER 触发器已用同形探针验证过到点触发；云端坐标见 `docs/cloud-daily-scan.md`；
- **仍缺**：FunctionGraph 控制台的触发器页与监控页截图（脚本拿不到，需人工截）；
  后端目前仍经 9102 替身调用函数②，要端到端走真云需 APIG 触发器或后端 SDK 通道；
- 仓库不含任何密钥。`backend/.env`、`cloud/*/.deployed.json`、`cloud/*/mode.txt`
  均在 gitignore 中，接手时需自行生成。

## 交接注意

1. 种子账号密码不在仓库里，向原负责人索取；
2. MySQL 是便携版，机器重启后不会自启，需手动拉起（见第 1 步）；
3. 统计以 UTC+8 切自然日，数据库连接固定 `time_zone='+00:00'`，改时区会让日切算错；
4. 占比只认云端结果，云端失败就返回 503 并让页面显示"统计暂不可用"，
   不要为了"好看"加本地兜底——这是第 2 周的验收要求。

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

## 测试

后端（需要 MySQL、API、替身都在运行）：

```powershell
$env:DEMO_PASSWORD = "<种子账号密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

当前结果：71 条通过，约 130 秒（含两条并发慢测试）。

前端页面自动化（需要 dev server、API、替身）：

```powershell
cd frontend
$env:E2E_PASSWORD = "<种子账号密码>"
npm run e2e
```

11 项检查，覆盖登录、周报数字自洽、差值符号、云端占比、降级文案、控制台无异常。
截图输出到 `frontend/e2e/artifacts/`（已 gitignore）。

用例清单见 `docs/week2-test-cases.md`。

## 云函数部署

开发期用本地替身跑通契约，真实部署需要华为云 AK/SK：

```powershell
$env:HW_AK="..."; $env:HW_SK="..."
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run   # 不联网，先验打包
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py             # 真实创建或更新
.\.venv\Scripts\python.exe cloud\subject_ratio\verify_cloud.py       # 契约与时延自检
```

完整步骤、免费额度取证与常见报错见 `docs/cloud-deploy.md`。

## 当前状态与已知缺口

- 第 1、2 周功能已完成，后端 71 条测试、前端 11 项页面检查全部通过；
- 第 2 周验收对账见 `docs/milestone-2-acceptance.md`；
- **唯一缺口**：科目占比云函数尚未部署到真实 FunctionGraph。本机没有华为云凭证，
  因此还没有属于本系统的云调用记录与费用中心截图。补齐只需一次 `deploy.py`；
- 仓库不含任何密钥。`backend/.env`、`cloud/subject_ratio/.deployed.json`、
  `mode.txt` 均在 gitignore 中，接手时需按第 3 步自行生成。

## 交接注意

1. 种子账号密码不在仓库里，向原负责人索取；
2. MySQL 是便携版，机器重启后不会自启，需手动拉起（见第 1 步）；
3. 统计以 UTC+8 切自然日，数据库连接固定 `time_zone='+00:00'`，改时区会让日切算错；
4. 占比只认云端结果，云端失败就返回 503 并让页面显示"统计暂不可用"，
   不要为了"好看"加本地兜底——这是第 2 周的验收要求。

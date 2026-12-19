# 智学时光 · 学生学习时间管理与效率分析系统（项目 20）

学生记录专注学习时长，按科目与周维度做统计分析，并对连续学习与用眼休息给出提醒；
班主任查看班级汇总与匿名时长榜（小班隐私保护），管理员维护科目与勋章规则。

- **学生端**：学习任务（一次性 / 长期）、专注番茄钟（推荐模式 25+5 / 自定义时长）、
  学习总览、学习分析（七日趋势、科目占比、勋章）、学习周报（本周对比、下周预估、导出 Excel）
- **班主任端**：班级汇总、科目构成、匿名时长榜、班级学生名单；4 人班整页静默（仅名单可见）
- **管理员端**：科目维护、勋章规则维护（改规则后立即按新门槛补发），无任何代记时长入口

---

## 一、交付内容

| 交付物 | 位置 | 说明 |
|---|---|---|
| 源代码 | 本仓库全部目录 | 不含 `.env`、`.venv/`、`node_modules/`、数据库数据等本地运行文件 |
| README | `README.md` | 本文件：环境、依赖、初始化数据、启动命令、演示账号 |
| 功能演示视频 | `交付内容/演示视频.mp4` | 2 分 39 秒，8 项内容（含华为云函数及定时颁奖执行证据）；拍摄记录见 `docs/video-script.md` |
| AI 辅助使用记录 | `docs/ai-usage.md` | 3 条，含提问摘要、采纳内容、人工修改、修改前后关键代码 |
| 需求对账 | `docs/requirements-checklist.md` | R01–R22 逐条完成情况与证据位置 |

**交付方式：直接交付项目文件夹（含上述文件），不打包压缩。**

---

## 二、环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 | 开发与演示环境；Linux/macOS 可用，命令自行调整 |
| Python | 3.14 | 后端 FastAPI 与脚本 |
| Node.js | 20.19+ 或 22.12+（建议 22 LTS 及以上） | 前端 Vite；避免使用低版本 Node |
| MySQL | 8.0.16+ | 建表用到 CHECK 约束 |
| 浏览器 | Chrome / Edge | 页面自动化用系统 Edge（`E2E_CHANNEL=msedge`） |
| 云函数 | 可选 | 本地替身即可完整运行；真云需华为云 FunctionGraph 免费额度 |

---

## 三、依赖安装

```powershell
# 1. 后端依赖（在项目根目录创建虚拟环境）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2. 种子脚本依赖
.\.venv\Scripts\python.exe -m pip install -r scripts\requirements-seed.txt

# 3. 前端依赖
Push-Location frontend
npm ci
Pop-Location
```

`backend/requirements.txt` 已包含 FastAPI、SQLAlchemy、PyMySQL、openpyxl（Excel 导出）、
华为云 SDK（huaweicloudsdkcore / huaweicloudsdkfunctiongraph）等全部后端依赖。

可选：前端演示模式环境变量（默认关闭，不配置即可；见 4.5）：

```powershell
if (-not (Test-Path frontend\.env.local)) { Copy-Item frontend\.env.example frontend\.env.local }
```

---

## 四、初始化数据

### 4.1 建库建表

```powershell
# MySQL 服务先启动（名称以本机实际服务为准，管理员 PowerShell）
# Get-Service *mysql*
# Start-Service MySQL80
# 在项目根目录进入 MySQL 客户端；输入 root 密码
mysql -h 127.0.0.1 -P 3306 -u root -p
```

在上面打开的 MySQL 提示符中（不是 PowerShell），执行：

```sql
SOURCE scripts/schema.sql;
```

使用 MySQL Workbench 时，也可打开同一个 SQL 文件执行。MySQL 客户端未加入 PATH 时先添加 bin 目录，或使用实际 mysql.exe 路径。

`schema.sql` 会创建数据库 `study_time_db` 与 9 张表（用户、班级、科目、任务、专注会话、
学习记录、勋章规则、已颁勋章、每日提醒），并写入基础科目。

> **已有旧版数据库升级**：`CREATE TABLE IF NOT EXISTS` 不会给已存在的表补字段。
> 旧库需按 `docs/T1.5-legacy-db-upgrade.md` 检查并补齐 `tasks.recurring`、
> `focus_sessions.is_test` 与 `chk_focus_minutes`（`rest_minutes >= 0`）；全新安装直接执行 `schema.sql` 即可。

### 4.2 创建后端应用账号

`schema.sql` 不创建 MySQL 账号，需要手动建一个（密码自定，并写进 `backend/.env`）。在第 4.1 节的 MySQL 提示符中继续执行；如果账号已存在，跳过 CREATE USER 并核查权限：

```sql
CREATE USER 'study_time_app'@'localhost' IDENTIFIED BY '<自定密码>';
GRANT SELECT, INSERT, UPDATE, DELETE ON study_time_db.* TO 'study_time_app'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

### 4.3 灌入演示数据

仅在独立、空白或专用本地演示库执行。种子脚本固定连接 127.0.0.1:3306 / study_time_db，并拒绝存在非演示账号的库；不能用来初始化正式或共享数据。回到 PowerShell 项目根目录：

```powershell
.\.venv\Scripts\python.exe scripts\seed_demo.py
```

按提示交互输入：**MySQL root 密码** → **演示登录密码（10 位以上，两遍）**。

种子脚本会创建：

| 内容 | 说明 |
|---|---|
| 2 个班级 | `DEMO-Class-6`（6 人）、`DEMO-Class-4`（4 人） |
| 13 个账号 | 10 名学生、2 名班主任、1 名管理员（显示名见第六节） |
| 4 个完整周数据 | 6 人班学生 1：100 / 120 / 80 / 100 分钟（用于下周预估 = 100） |
| 连续 7 天数据 | 学生 3：最近 7 个自然日每天 10 分钟（含今天，用于勋章） |
| 勋章规则 | 连续 7 天学习，默认启用 |

> 种子密码**不在仓库里**：复现者自己设定即可（自行设置 10 位以上密码，不要写进仓库或交付文件）。
> 种子脚本仅可在独立演示库重复执行，跨天重跑会按当天重新生成 4 个完整周与连续 7 天数据。

### 4.4 配置后端 `.env`

```powershell
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
# 分别执行两次，生成不同的随机串，保存到本地 .env（不要截图或提交）
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
notepad backend\.env
# DB_* 填 4.2 的应用账号密码；JWT_SECRET 与 SCHEDULE_TOKEN 填各自随机串。
# 本地模式 CLOUD_MODE=stub，两个 URL 按表内地址填写；不要保留默认密钥占位符。
```

关键变量：

| 变量 | 说明 |
|---|---|
| `DB_HOST/PORT/NAME/USER/PASSWORD` | MySQL 连接（应用账号） |
| `JWT_SECRET` | JWT 签名密钥，**至少 32 字符** |
| `SCHEDULE_TOKEN` | 内部调度令牌，**至少 16 字符**；缺失时扫描入口一律 503 |
| `CLOUD_MODE` | `stub`：走本地替身；`sdk`：走华为云 SDK 真云；`auto`：有真云配置走真云否则替身 |
| `CLOUD_FUNCTION_URL` | 占比函数地址（stub 模式：`http://127.0.0.1:9101/`） |
| `CLOUD_DAILY_SCAN_URL` | 连续扫描函数地址（stub 模式：`http://127.0.0.1:9102/`） |
| `CLOUD_TIMEOUT_SECONDS / CLOUD_DAILY_SCAN_TIMEOUT_SECONDS` | HTTP 替身超时，默认 3 / 5 秒 |
| `HW_CONNECT_TIMEOUT_SECONDS / HW_READ_TIMEOUT_SECONDS` | SDK 连接 / 读取超时，默认 5 / 30 秒；修改后重启 API |
| `HW_*` | 真云配置（`CLOUD_MODE=sdk` 时必填真实区域、项目 ID、两个 URN、AK/SK；密钥不提交仓库） |
| `FOCUS_DEMO_MODE` | 10 秒演示模式开关，默认 `false`；仅演示数据库可设 `true`。开启后演示会话 10 秒完成，**不写入学习记录**（不计入统计、勋章、提醒） |

首次安装后请确认 `DB_PASSWORD`、`JWT_SECRET`、`SCHEDULE_TOKEN` 已填写，两个本地替身 URL 与端口正确。不要覆盖已有 .env；旧版本应先按迁移说明升级。

### 4.5 前端环境变量（可选，演示模式需要）

`frontend/.env.local` 是本地文件（不提交），控制页面是否显示「10 秒演示模式」开关：

```powershell
if (-not (Test-Path frontend\.env.local)) { Copy-Item frontend\.env.example frontend\.env.local }
```

```dotenv
VITE_FOCUS_DEMO_MODE=false   # 默认；演示时改为 true（须同时把 backend\.env 的 FOCUS_DEMO_MODE 设为 true）
```

不配置时默认关闭：页面只有「推荐模式 / 自定义时长」，没有演示开关。

---

## 五、启动命令

请分别打开四个 PowerShell 窗口，每个窗口先进入当前项目根目录（包含 backend、frontend、cloud、scripts 的目录）。MySQL 应已经在第 4 节启动、完成建库和配置。不要把下列四组命令粘贴进同一个窗口，服务会持续在前台运行。

**窗口 A：科目占比替身（stub 模式）**

```powershell
.\.venv\Scripts\python.exe cloud\subject_ratio\local_stub.py --port 9101
```

**窗口 B：连续学习扫描替身（stub 模式）**

```powershell
.\.venv\Scripts\python.exe cloud\daily_scan\local_stub.py --port 9102
```

**窗口 C：后端 API**

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

**窗口 D：前端**

```powershell
Set-Location frontend
npm run dev
```

在额外 PowerShell 窗口执行健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/db-health
```

两项返回 status=ok、db-health 显示 database=connected 后，打开 <http://127.0.0.1:5173/>，用第六节演示账号登录。

默认本地替身用于开发、自动化测试和无云凭据时的运行；需要真云演示时，填好 `HW_*` 并设置 `CLOUD_MODE=sdk` 后重启 API，可不启动 A/B。真云回调须由可访问的 HTTPS 后端接收，详见第八节；不要把本地替身冒充真云测试。

### 开启 10 秒演示模式（可选，仅演示用）

演示模式默认关闭。需要演示 10 秒完成流程时：

1. `backend/.env` 设 `FOCUS_DEMO_MODE=true`，重启 API；
2. `frontend/.env.local` 设 `VITE_FOCUS_DEMO_MODE=true`，重启 Vite。

开启后专注页出现「10秒演示模式」开关：无论推荐模式还是自定义时长，10 秒结束会话；
**不生成学习记录**（不计入学习统计、勋章、180 分钟提醒）。正式环境保持 `false`；
未开启时客户端直接传 `test_mode=true` 会被后端以 403「演示模式未启用」拒绝。

---

## 六、演示账号

| 登录用户名 | 显示名 | 角色 | 班级 / 说明 |
|---|---|---|---|
| `demo6_s01` | 6人班_学生1 | 学生 | 6 人班；4 周 100/120/80/100，下周预估 100 |
| `demo6_s02` | 6人班_学生2 | 学生 | 6 人班；今天两段 25 分钟（科目占比演示） |
| `demo6_s03` | 6人班_学生3 | 学生 | 6 人班；连续 7 天；扫描成功后获勋章（勋章/黄色提示演示） |
| `demo6_s04` ~ `demo6_s06` | 6人班_学生4 ~ 6 | 学生 | 6 人班 |
| `demo4_s01` ~ `demo4_s04` | 4人班_学生1 ~ 4 | 学生 | 4 人班；可验证 4 人班学生导出本人周报 |
| `demo_teacher6` | 6人班_班主任 | 班主任 | 6 人班（汇总 + 匿名榜 + 名单） |
| `demo_teacher4` | 4人班_班主任 | 班主任 | 4 人班（整页静默，仅名单可见） |
| `demo_admin` | 管理员 | 管理员 | 科目维护、勋章规则维护 |

**密码**：种子脚本运行时自己设定的那个（不在仓库中）。
匿名榜显示的是服务端哈希编号（如 `学生#1928`），与上面的显示名无关。

---

## 七、页面与功能导览

| 角色 | 页面 | 演示要点 |
|---|---|---|
| 学生 | 学习总览 | 今日/近 7 天/专注次数/平均自评、七日趋势、学习建议（连续学习胶囊达门槛变黄） |
| 学生 | 学习任务 | 创建一次性 / 长期任务；长期任务可反复用于专注并显示累计次数 |
| 学生 | 专注番茄钟 | 推荐模式（25 分钟 + 5 分钟休息倒计时）/ 自定义 1–120 分钟（不休息）；10 秒演示模式（默认关闭，需 `FOCUS_DEMO_MODE=true` + `VITE_FOCUS_DEMO_MODE=true`，不写学习记录） |
| 学生 | 学习分析 | 本周 vs 上周、科目占比（云端计算）、七日趋势、学习勋章（含连续进度） |
| 学生 | 学习周报 | 本周/上周/差值、4 个完整周、下周预估（= 4 周平均）、导出 Excel |
| 班主任 | 班级看板 | 汇总卡、科目构成、匿名时长榜、班级学生名单；4 人班静默（无分钟）但保留名单 |
| 管理员 | 基础配置 | 科目维护、勋章规则维护；改规则后立即按新门槛补发勋章；无代记时长入口 |

---

## 八、云端计算（华为云 FunctionGraph）

两个函数（均已真实部署，坐标见 `docs/cloud-daily-scan.md`）：

| 函数 | 作用 | 触发 |
|---|---|---|
| `study-time-subject-ratio` | 科目时长占比 | 后端 SDK 同步调用（页面显示云端结果） |
| `study-time-daily-scan` | 连续天数判定（门槛 1–365 可调） | TIMER 触发器每日 01:00（Asia/Shanghai）→ 回调后端扫描入口；也支持手工触发 |

- **本地替身**：`cloud/*/local_stub.py`，行为由 `mode.txt` 控制（`ok` / `slow` / `error` / `badjson`），
  用于覆盖超时、降级与坏响应；
- **真云部署**：

  ```powershell
  $env:HW_AK="..."; $env:HW_SK="..."; $env:NO_PROXY="*"
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py   # 顺带创建 TIMER 触发器
  .\.venv\Scripts\python.exe cloud\daily_scan\verify_cloud.py --runs 3
  ```

- **每日定时链路（第 3 周补修）**——两种方式任选：

  1. **真云 TIMER → 函数② 回调后端**：在函数② 的环境变量里配置
     `CALLBACK_URL`（后端公网扫描地址，如 `https://<后端>/api/internal/badges/scan`）、
     `SCHEDULE_TOKEN`（与后端 `.env` 相同）、`CALLBACK_TIMEOUT_SECONDS`（可选，默认 25）。
     TIMER 触发时函数② 识别为定时器事件后 POST 一次后端；未配置 `CALLBACK_URL` 时只判定不回调（`dispatch.status=skipped`）；
  2. **本机演示（后端只在 127.0.0.1）**：公网函数连不到本机，用 Windows 计划任务代替第 1 步：

     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1
     # 注销：powershell -ExecutionPolicy Bypass -File scripts\register_daily_scan_task.ps1 -Remove
     ```

     每天 01:00 调用 `scripts\run_daily_scan.py --trigger timer`；令牌自动从 `backend\.env` 读取。

- **手工触发**（与定时走同一 `/api/internal/badges/scan` 入口、同一判定）：

  ```powershell
  .\.venv\Scripts\python.exe scripts\run_daily_scan.py --trigger manual
  .\.venv\Scripts\python.exe scripts\run_daily_scan.py --trigger timer --dry-run   # 只看判定不落库
  ```

  令牌自动读取 `backend\.env` 的 `SCHEDULE_TOKEN`（无需手动设置环境变量）。

- **连续天数口径**（第 3 周补修）：今天无记录不算断签（从昨天往回数）；连续区间起点不变，
  同一连续期只颁一条；勋章门槛 1–365 可调（管理员端修改后立即按新门槛补发）。
- **免费额度**：两个函数与定时触发器均处在 FunctionGraph 免费额度内（调用次数、资源使用时间、
  日志流量），未开通任何付费套餐；额度测算与截图说明见 `docs/cloud-deploy.md` 第 7 节；
- **手工触发与定时触发一致**：两者都走 `/api/internal/badges/scan`，同一函数、同一判定；
  重复触发不产生第二条勋章（`docs/week4-test-cases.md` 有对应用例）。

---

## 九、测试与最终验收

**只允许在独立、可丢弃的本地演示数据库上运行下列测试。** 测试会写入和删除测试账号的任务、学习记录、提醒、勋章，也可能临时修改全局规则。请先备份，不能连接正式库或共享库；确认正在运行的 API 与此测试进程连接的是同一个独立演示库；不要并行运行测试套件。初始化新演示库后，按第 4.3 节创建种子数据；API、两个替身与前端都保持运行。

历史真实执行日志与 32 组记录见 `docs/test-execution-record.md`、`docs/execution-logs/`；新增修复证据见 `docs/week2-t2.2-t2.4-fix-notes.md`、`docs/week3-timer-chain-evidence.md`。这些是对应历史版本的记录，**不是本最终交付版本重新执行全量的证明**。本次交付整理的实际验证与待办见 `docs/T4.5-final-delivery.md`。

### 9.1 后端全量（默认关闭演示）

后端 `CLOUD_MODE=stub`、`FOCUS_DEMO_MODE=false`，重启 API。确保 9101、9102 两个替身运行，并在项目根目录新开 PowerShell：

```powershell
# 凭据仅在当前 PowerShell 会话使用，不写入文件或命令历史
$credential = Get-Credential -UserName 'demo_admin' -Message '输入种子演示密码（用户名保持即可）'
$env:DEMO_PASSWORD = $credential.GetNetworkCredential().Password
$logDir = Join-Path (Get-Location) 'docs\execution-logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$ErrorActionPreference = "Continue" # unittest 的进度写到 stderr，保留原始日志
$logFile = Join-Path $logDir "final-backend-$(Get-Date -Format yyyyMMdd-HHmmss).log"
& .\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v 2>&1 | Tee-Object -FilePath $logFile
if ($LASTEXITCODE -ne 0) { throw '后端全量有失败；请保留日志' }
```

正常情况下 opt-in 演示隔离用例会跳过一次（下节单独运行）。其余跳过须核查原因，不能只凭 OK 判定全量通过。

### 9.2 10 秒演示隔离（单独运行）

仅在演示库将 `backend/.env` 的 `FOCUS_DEMO_MODE=true` 后重启 API；同一测试窗口执行：

```powershell
$env:RUN_LIVE_FOCUS_DEMO_TEST = '1'
& .\.venv\Scripts\python.exe -m unittest tests.test_focus_demo_isolation -v 2>&1 | Tee-Object -FilePath (Join-Path $logDir "final-demo-isolation-$(Get-Date -Format yyyyMMdd-HHmmss).log")
$demoExit = $LASTEXITCODE
Remove-Item Env:RUN_LIVE_FOCUS_DEMO_TEST -ErrorAction SilentlyContinue
if ($demoExit -ne 0) { throw '演示隔离测试有失败' }
```

跑完（无论通过或失败）把 `FOCUS_DEMO_MODE=false` 改回并重启 API；若开启了前端演示开关也改回、重启 Vite。应验证 10 秒演示返回 0 分钟，不增加正式学习记录；并验证默认关闭时后端拒绝演示请求。

### 9.3 三端页面回归与前端构建

如需要重新获得标准数据，在确认独立演示库后，按第 4.3 节重新 seed；seed 不会恢复已有勋章规则；请在管理员页核对基础科目及勋章规则，恢复为启用且门槛 7 天。测试数据清理不会自动保证全新数据库状态。后端、替身及前端保持启动，从同一测试窗口执行：

```powershell
$env:E2E_PASSWORD = $env:DEMO_PASSWORD
$env:DEMO_PASSWORD = $null
$credential = $null
$env:E2E_CHANNEL = 'msedge'
Push-Location frontend
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
    foreach ($role in @('student', 'teacher', 'admin')) {
        npm run "e2e:$role" 2>&1 | Tee-Object -FilePath (Join-Path $logDir "final-e2e-$role-$(Get-Date -Format yyyyMMdd-HHmmss).log")
        if ($LASTEXITCODE -ne 0) { throw "页面测试失败：$role" }
    }
} finally {
    Pop-Location
    Remove-Item Env:E2E_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:E2E_CHANNEL -ErrorAction SilentlyContinue
}
```

若本机没有 Edge，先安装 Edge 或用 Playwright 对应的浏览器通道。页面测试产物在 `frontend/e2e/artifacts/`；仅将审查过的脱敏日志作为证据同步到交付目录。完成后手工核对三个角色以及真云 SDK 调用、定时任务链路，记录实际结果。从仓库根目录执行测试时，在脱敏检查并确认日志真实通过后，将新增日志同步到交付目录：

```powershell
Copy-Item docs\execution-logs\final-*.log "交付内容\docs\execution-logs"
```

---

## 十、演示数据复位

演示前优先在全新的、独立本地演示数据库上运行第 4.3 节的种子脚本。已有演示数据可使用最小化复位；**真实学习数据、共用数据库禁止运行复位或回归测试**。种子脚本仅面向固定本地库 `study_time_db`，会重建演示任务记录、重置演示账号密码、恢复演示科目；存在非演示账号时直接拒绝。

- `scripts/reset_demo_min.ps1`：从 PATH 查找 MySQL 客户端，也可传入实际 `-MysqlExe` 路径。仅允许固定本地演示库（127.0.0.1/localhost:3306、study_time_db）且不存在非演示用户名；执行前须确认。复位后会清理 demo6_s03 勋章并按当前规则触发补发；其他正常任务不主动删除。
- `scripts/reset_demo.ps1`：原彻底复位可能删除所有正常任务、学习记录及勋章，最终交付**禁用旧的破坏性操作**；需要彻底重来时，请另行创建全新独立演示环境，而非清除正在使用的数据库。

```powershell
# 在项目根目录执行，仅针对独立演示库，按提示输入 RESET DEMO 确认
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo_min.ps1
# MySQL 没有加入 PATH 时（将示例路径换为本机路径）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo_min.ps1 -MysqlExe 'C:\mysql\bin\mysql.exe'
```

最小化脚本可加 `-SkipSeed`（不重建种子）或 `-SkipScan`（不触发扫描）。需要本地 MySQL、API，并根据云模式启动替身或配置真云。旧版数据库结构迁移参见 `docs/T1.5-legacy-db-upgrade.md`。

---

## 十一、常见问题

| 现象 | 处理 |
|---|---|
| API 启动即退出 | 先确认 MySQL 已启动、`backend/.env` 存在且账号密码正确 |
| 页面百分比显示「统计暂不可用」 | 云函数/替身不可用；stub 模式检查 9101 是否在跑，sdk 模式检查 AK/SK 与函数是否部署 |
| 登录失败 | 密码是 seed 时自己输入的；忘记可重跑 `seed_demo.py` 重新设定 |
| 4 人班看不到汇总 | 设计如此（小班保护）：人数 < 5 只显示静默提示与班级名单 |
| 演示时今日数据为 0、勋章不对 | 跨天了：重跑 `scripts/reset_demo_min.ps1`（仅独立演示库，先确认） |
| 点击开始专注提示 403「演示模式未启用」 | 演示模式默认关闭：`backend/.env` 设 `FOCUS_DEMO_MODE=true` 并重启 API；页面还需 `frontend/.env.local` 设 `VITE_FOCUS_DEMO_MODE=true` 并重启 Vite |
| 演示模式完成但没有学习记录 | 设计如此：演示会话不写 `study_records`，不计入统计、勋章与提醒 |
| 旧库升级后报 503（缺列/约束） | 按 `docs/T1.5-legacy-db-upgrade.md` 补齐 `tasks.recurring`、`focus_sessions.is_test`、`chk_focus_minutes` |
| 定时触发没有回调 / 没有颁奖 | 真云：函数② 配 `CALLBACK_URL` + `SCHEDULE_TOKEN`；本机：运行 `scripts/register_daily_scan_task.ps1`（API 须在计划触发时持续运行） |
| 测试失败于云端降级用例 | 测试前把 `CLOUD_MODE` 切 `stub` 并重启 API |

---

## 十二、项目结构

```
backend/     FastAPI 应用（鉴权、任务、专注、统计、周报、勋章、提醒、班级、管理端、云调用）
cloud/       FunctionGraph 函数源码、本地替身、部署与自检脚本
frontend/    Vue 3 单页应用（按角色分组件）+ Playwright 页面自动化（e2e/）
scripts/     建库 SQL、种子数据、演示数据复位、权限矩阵、调度触发与计划任务脚本
tests/       后端测试（纯函数、真实 HTTP、真实数据库及并发专项）
docs/        规则口径、接口契约、验收记录、测试执行记录、演示视频脚本、AI 使用记录
```

---

## 十三、文档索引

| 文档 | 内容 |
|---|---|
| `docs/requirements-checklist.md` | 需求逐条对账（完成情况 + 证据位置） |
| `docs/development-handover.md` | 开发过程交接记录（周进度、接口清单、提交记录、已知缺口） |
| `docs/stats-rules.md` | 日切、连续天数、勋章、提醒的口径 |
| `docs/database-design.md` / `docs/database-er.md` | 数据库设计与 ER |
| `docs/cloud-deploy.md` | 云函数部署、免费额度、常见报错 |
| `docs/cloud-daily-scan.md` | 函数②与定时触发器、真云坐标 |
| `docs/class-privacy.md` | 小班隐私保护口径 |
| `docs/teacher-console.md` / `docs/admin-console.md` | 班主任端 / 管理员端说明 |
| `docs/week4-forecast.md` / `docs/week4-export.md` | 下周预估 / 周报导出规则与实测 |
| `docs/week4-test-cases.md` | 第 4 周验收用例（≥10 组，含并发专项） |
| `docs/test-execution-record.md` | 历史测试执行记录（≥10 组输入 / 预期 / 实际结果 / 证据） |
| `docs/T4.5-final-delivery.md` | 最终交付整理、独立检查及本机待执行的验收 |
| `docs/T1.5-focus-demo-fix.md` | 10 秒演示模式隔离修复（默认关闭、不写学习记录） |
| `docs/T1.5-legacy-db-upgrade.md` | 旧版数据库升级步骤（recurring / is_test / CHECK） |
| `docs/week3-fixes.md` / `docs/week3-fixes-evidence.md` | 第 3 周补修说明与验证记录（日期边界、可改门槛、每日定时链路） |
| `docs/ai-usage.md` | 3 条 AI 辅助使用记录（含修改前后代码） |
| `docs/video-script.md` | 演示视频拍摄记录（第二轮，8 项内容，2026-12-19） |
| `docs/page-copy-review.md` | 页面文案逐条校对（原文 / 建议 / 类型） |

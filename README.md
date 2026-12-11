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
| 功能演示视频 | 项目根 `学生学习时间管理与效率分析系统_功能演示.mp4` | 页面操作录屏，录制脚本见 `docs/video-script.md` |
| AI 辅助使用记录 | `docs/ai-usage.md` | 3 条，含提问摘要、采纳内容、人工修改、修改前后关键代码 |
| 需求对账 | `docs/requirements-checklist.md` | R01–R22 逐条完成情况与证据位置 |

**交付方式：直接交付项目文件夹（含上述文件），不打包压缩。**

---

## 二、环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 | 开发与演示环境；Linux/macOS 可用，命令自行调整 |
| Python | 3.14 | 后端 FastAPI 与脚本 |
| Node.js | 20+ | 前端 Vite（开发环境为 26） |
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
cd frontend
npm install
```

`backend/requirements.txt` 已包含 FastAPI、SQLAlchemy、PyMySQL、openpyxl（Excel 导出）、
华为云 SDK（huaweicloudsdkcore / huaweicloudsdkfunctiongraph）等全部后端依赖。

---

## 四、初始化数据

### 4.1 建库建表

```powershell
mysql -h 127.0.0.1 -P 3306 -u root -p < scripts\schema.sql
```

`schema.sql` 会创建数据库 `study_time_db` 与 9 张表（用户、班级、科目、任务、专注会话、
学习记录、勋章规则、已颁勋章、每日提醒），并写入基础科目。

### 4.2 创建后端应用账号

`schema.sql` 不创建 MySQL 账号，需要手动建一个（密码自定，并写进 `backend/.env`）：

```sql
CREATE USER 'study_time_app'@'localhost' IDENTIFIED BY '<自定密码>';
GRANT ALL PRIVILEGES ON study_time_db.* TO 'study_time_app'@'localhost';
FLUSH PRIVILEGES;
```

### 4.3 灌入演示数据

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

> 种子密码**不在仓库里**：复现者自己设定即可（演示建议统一输入 `Maomao070126`）。
> 种子脚本可重复执行（幂等），跨天重跑会按当天重新生成 4 个完整周与连续 7 天数据。

### 4.4 配置后端 `.env`

```powershell
Copy-Item backend\.env.example backend\.env
# 编辑 backend\.env：DB_* 填 4.2 的账号密码；JWT_SECRET / SCHEDULE_TOKEN 各填随机串；CLOUD_MODE=stub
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
| `HW_*` | 真云配置（`CLOUD_MODE=sdk` 时必填，密钥不提交仓库） |

---

## 五、启动命令

按顺序启动，**顺序不能反**：库没起 API 会退出，API 没起前端代理 502。

```powershell
# 1. MySQL（Windows 服务方式；便携版则手动拉起 mysqld）
Start-Service MySQL80

# 2. 后端 API（8000）
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. 云函数本地替身（两个函数各一个端口；stub 模式需要）
cd ..
.\.venv\Scripts\python.exe cloud\subject_ratio\local_stub.py --port 9101
.\.venv\Scripts\python.exe cloud\daily_scan\local_stub.py --port 9102

# 4. 前端（5173）
cd frontend
npm run dev
```

打开 <http://127.0.0.1:5173/>，用第六节的演示账号登录。

> 演示/录屏请把 `backend/.env` 的 `CLOUD_MODE` 设为 `sdk`（真云）并重启 API；
> 跑自动化测试前切回 `stub` 并重启 API（测试要覆盖云函数降级场景）。

---

## 六、演示账号

| 登录用户名 | 显示名 | 角色 | 班级 / 说明 |
|---|---|---|---|
| `demo6_s01` | 6人班_学生1 | 学生 | 6 人班；4 周 100/120/80/100，下周预估 100 |
| `demo6_s02` | 6人班_学生2 | 学生 | 6 人班；今天两段 25 分钟（科目占比演示） |
| `demo6_s03` | 6人班_学生3 | 学生 | 6 人班；连续 7 天，已获勋章（勋章/黄色提示演示） |
| `demo6_s04` ~ `demo6_s06` | 6人班_学生4 ~ 6 | 学生 | 6 人班 |
| `demo4_s01` ~ `demo4_s04` | 4人班_学生1 ~ 4 | 学生 | 4 人班；可验证 4 人班学生导出本人周报 |
| `demo_teacher6` | 6人班_班主任 | 班主任 | 6 人班（汇总 + 匿名榜 + 名单） |
| `demo_teacher4` | 4人班_班主任 | 班主任 | 4 人班（整页静默，仅名单可见） |
| `demo_admin` | 管理员 | 管理员 | 科目维护、勋章规则维护 |

**密码**：种子脚本运行时自己设定的那个（演示建议 `Maomao070126`，不在仓库中）。
匿名榜显示的是服务端哈希编号（如 `学生#1928`），与上面的显示名无关。

---

## 七、页面与功能导览

| 角色 | 页面 | 演示要点 |
|---|---|---|
| 学生 | 学习总览 | 今日/近 7 天/专注次数/平均自评、七日趋势、学习建议（连续学习胶囊达门槛变黄） |
| 学生 | 学习任务 | 创建一次性 / 长期任务；长期任务可反复用于专注并显示累计次数 |
| 学生 | 专注番茄钟 | 推荐模式（25 分钟 + 5 分钟休息倒计时）/ 自定义 1–120 分钟（不休息）；测试模式 10 秒完成（演示用） |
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
| `study-time-daily-scan` | 连续 7 日判定 | TIMER 触发器每日 01:00（Asia/Shanghai）+ 手工/定时共用入口 |

- **本地替身**：`cloud/*/local_stub.py`，行为由 `mode.txt` 控制（`ok` / `slow` / `error` / `badjson`），
  用于覆盖超时、降级与坏响应；
- **真云部署**：

  ```powershell
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py   # 顺带创建 TIMER 触发器
  .\.venv\Scripts\python.exe cloud\daily_scan\verify_cloud.py --runs 3
  ```

- **免费额度**：两个函数与定时触发器均处在 FunctionGraph 免费额度内（调用次数、资源使用时间、
  日志流量），未开通任何付费套餐；额度测算与截图说明见 `docs/cloud-deploy.md` 第 7 节；
- **手工触发与定时触发一致**：两者都走 `/api/internal/badges/scan`，同一函数、同一判定；
  重复触发不产生第二条勋章（`docs/week4-test-cases.md` 有对应用例）。

---

## 九、测试

后端（需要 MySQL、API、9101 与 9102 替身都在运行，且 `CLOUD_MODE=stub`）：

```powershell
$env:DEMO_PASSWORD = "<种子密码>"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

当前共 **144 条，全部通过**（含并发与 65 秒专注等待的慢测试，约 3–4 分钟）。

前端页面自动化（需要 API、替身与 `npm run dev`）：

```powershell
cd frontend
$env:E2E_PASSWORD = "<种子密码>"
$env:E2E_CHANNEL = "msedge"    # 使用系统 Edge，避免下载 Chromium
npm run e2e:student   # 14 项
npm run e2e:teacher   # 11 项
npm run e2e:admin     # 7 项
```

共 **32 项页面检查**，截图输出到 `frontend/e2e/artifacts/`（已 gitignore）。
越权矩阵（27 行 × 4 角色 = 108 次请求）见 `docs/week3-permission-matrix.md`。

---

## 十、演示数据复位

演示/录屏前需要把数据恢复到标准状态（当天 4 个完整周、连续 7 天含今天、勋章已颁）。
仓库提供两个脚本，按需要选择：

| 脚本 | 用途 | 会动什么 |
|---|---|---|
| `scripts/reset_demo_min.ps1` | **日常演示前用（推荐）** | 重跑 seed（只重建 `[DEMO]` 任务与记录）、补今日连续学习记录、清 `demo6_s03` 旧勋章、补发勋章；**不删除**学生自己的任务/记录、**不动**其他学生勋章、勋章规则与科目 |
| `scripts/reset_demo.ps1` | 彻底重来（谨慎） | 在最小化基础上，额外**删除所有非 `[DEMO]` 任务及其记录**、**删除全部勋章**、把勋章门槛改回 7 天 |

```powershell
# 日常（最小化，推荐）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo_min.ps1

# 彻底重来（会清除非种子数据，确认无误再用）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo.ps1
```

两个脚本都可加 `-SkipSeed`（不重建种子数据，只补今日记录与勋章）与 `-SkipScan`（不触发扫描）。

## 十一、常见问题

| 现象 | 处理 |
|---|---|
| API 启动即退出 | 先确认 MySQL 已启动、`backend/.env` 存在且账号密码正确 |
| 页面百分比显示「统计暂不可用」 | 云函数/替身不可用；stub 模式检查 9101 是否在跑，sdk 模式检查 AK/SK 与函数是否部署 |
| 登录失败 | 密码是 seed 时自己输入的；忘记可重跑 `seed_demo.py` 重新设定 |
| 4 人班看不到汇总 | 设计如此（小班保护）：人数 < 5 只显示静默提示与班级名单 |
| 演示时今日数据为 0、勋章不对 | 跨天了：重跑 `scripts/reset_demo.ps1` |
| 测试失败于云端降级用例 | 测试前把 `CLOUD_MODE` 切 `stub` 并重启 API |

---

## 十二、项目结构

```
backend/     FastAPI 应用（鉴权、任务、专注、统计、周报、勋章、提醒、班级、管理端、云调用）
cloud/       FunctionGraph 函数源码、本地替身、部署与自检脚本
frontend/    Vue 3 单页应用（按角色分组件）+ Playwright 页面自动化（e2e/）
scripts/     建库 SQL、种子数据、演示数据复位、权限矩阵、调度触发脚本
tests/       后端测试（真实 HTTP + 真实数据库，144 条）
docs/        规则口径、接口契约、验收记录、演示视频脚本、AI 使用记录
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
| `docs/ai-usage.md` | 3 条 AI 辅助使用记录（含修改前后代码） |
| `docs/video-script.md` | 演示视频分镜脚本与录制前准备 |
| `docs/page-copy-review.md` | 页面文案逐条校对（原文 / 建议 / 类型） |

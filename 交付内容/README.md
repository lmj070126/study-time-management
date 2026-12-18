# 智学时光 · 学生学习时间管理与效率分析系统（项目 20）

学生记录专注学习时长，按科目与周维度做统计分析，并对连续学习与用眼休息给出提醒；
班主任查看班级汇总与匿名时长榜（小班隐私保护），管理员维护科目与勋章规则。

- **学生端**：学习任务（一次性 / 长期）、专注番茄钟（推荐模式 25+5 / 自定义时长）、
  学习总览、学习分析（七日趋势、科目占比、勋章）、学习周报（本周对比、下周预估、导出 Excel）
- **班主任端**：班级汇总、科目构成、匿名时长榜、班级学生名单；4 人班整页静默（仅名单可见）
- **管理员端**：科目维护、勋章规则维护（改规则后立即按新门槛补发），无任何代记时长入口

---

## 一、交付内容

```
交付内容/
├── README.md                  ← 本文件：环境、依赖、初始化数据、启动命令
├── AI辅助使用记录.md           ← 3 条 AI 辅助使用记录（含修改前后关键代码）
├── 演示视频.mp4               ← 功能演示视频（页面操作录屏，约 3 分 10 秒）
├── 云资源要求/                 ← 华为云 FunctionGraph 控制台截图（函数资源等）
├── backend/                   ← 后端（FastAPI）
├── frontend/                  ← 前端（Vue 3 + Vite）
├── cloud/                     ← 云函数源码（subject_ratio、daily_scan）+ 本地替身 + 部署脚本
└── scripts/                   ← 建库、种子数据、演示数据复位
```

**交付方式：直接交付本文件夹（不压缩）。**
环境中不包含 `.env`、`.venv/`、`node_modules/`、数据库数据等本地运行文件，按本文档第三、四节生成即可。

---

## 二、环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 | 开发与演示环境；Linux/macOS 可用，命令自行调整 |
| Python | 3.14 | 后端 FastAPI 与脚本 |
| Node.js | 20+ | 前端 Vite（开发环境为 26） |
| MySQL | 8.0.16+ | 建表用到 CHECK 约束 |
| 浏览器 | Chrome / Edge | 页面展示 |
| 云函数 | 可选 | 本地替身即可完整运行；真云需华为云 FunctionGraph 免费额度 |

---

## 三、依赖安装

```powershell
# 1. 后端依赖（在交付内容目录下创建虚拟环境）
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

可选：前端演示模式环境变量（默认关闭，不配置即可；见 4.5）：

```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

---

## 四、初始化数据

### 4.1 建库建表

```powershell
mysql -h 127.0.0.1 -P 3306 -u root -p < scripts\schema.sql
```

`schema.sql` 会创建数据库 `study_time_db` 与 9 张表（用户、班级、科目、任务、专注会话、
学习记录、勋章规则、已颁勋章、每日提醒），并写入基础科目。

> **已有旧版数据库升级**：`CREATE TABLE IF NOT EXISTS` 不会给已存在的表补字段。
> 旧库需检查并补齐 `tasks.recurring`（`BOOLEAN NOT NULL DEFAULT FALSE`）、
> `focus_sessions.is_test`（`BOOLEAN NOT NULL DEFAULT FALSE`）与 `chk_focus_minutes`
> （`planned_minutes > 0 AND rest_minutes >= 0`）；全新安装直接执行 `schema.sql` 即可。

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

> 种子密码**不在任何文件里**：运行时自己设定即可（演示建议统一输入 `Maomao070126`）。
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
| `FOCUS_DEMO_MODE` | 10 秒演示模式开关，默认 `false`；仅演示数据库可设 `true`。开启后演示会话 10 秒完成，**不写入学习记录**（不计入统计、勋章、提醒） |
| `HW_*` | 真云配置（`CLOUD_MODE=sdk` 时必填，密钥不提交仓库） |

### 4.5 前端环境变量（可选，演示模式需要）

`frontend/.env.local` 是本地文件（不提交），控制页面是否显示「10 秒演示模式」开关：

```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

```dotenv
VITE_FOCUS_DEMO_MODE=false   # 默认；演示时改为 true（须同时把 backend\.env 的 FOCUS_DEMO_MODE 设为 true）
```

不配置时默认关闭：页面只有「推荐模式 / 自定义时长」，没有演示开关。

---

## 五、启动命令

按顺序启动，**顺序不能反**：库没起 API 会退出，API 没起前端代理 502。

```powershell
# 1. MySQL（Windows 服务方式，需管理员 PowerShell；便携版则手动拉起 mysqld）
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

> 默认 `CLOUD_MODE=stub` 时占比/扫描走本地替身即可完整运行；
> 配置了华为云真云（`HW_*`）后可设 `CLOUD_MODE=sdk` 并重启 API，页面占比由云端函数计算。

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
| `demo6_s03` | 6人班_学生3 | 学生 | 6 人班；连续 7 天，已获勋章（勋章/黄色提示演示） |
| `demo6_s04` ~ `demo6_s06` | 6人班_学生4 ~ 6 | 学生 | 6 人班 |
| `demo4_s01` ~ `demo4_s04` | 4人班_学生1 ~ 4 | 学生 | 4 人班；可验证 4 人班学生导出本人周报 |
| `demo_teacher6` | 6人班_班主任 | 班主任 | 6 人班（汇总 + 匿名榜 + 名单） |
| `demo_teacher4` | 4人班_班主任 | 班主任 | 4 人班（整页静默，仅名单可见） |
| `demo_admin` | 管理员 | 管理员 | 科目维护、勋章规则维护 |

**密码**：种子脚本运行时自己设定的那个（演示建议 `Maomao070126`，不在任何交付文件中）。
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

两个函数（均已真实部署，控制台截图见 `云资源要求/`）：

| 函数 | 作用 | 触发 |
|---|---|---|
| `study-time-subject-ratio` | 科目时长占比 | 后端 SDK 同步调用（页面显示云端结果） |
| `study-time-daily-scan` | 连续天数判定（门槛 1–365 可调） | TIMER 触发器每日 01:00（Asia/Shanghai）→ 回调后端扫描入口；也支持手工触发 |

- **本地替身**：`cloud/*/local_stub.py`，行为由同目录 `mode.txt` 控制（`ok` / `slow` / `error` / `badjson`），
  用于覆盖超时、降级与坏响应（`mode.txt` 不存在时默认 `ok`）；
- **真云部署**（可选）：

  ```powershell
  $env:HW_AK="..."; $env:HW_SK="..."; $env:NO_PROXY="*"
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py --dry-run
  .\.venv\Scripts\python.exe cloud\daily_scan\deploy.py   # 顺带创建 TIMER 触发器
  ```

- **每日定时链路**——两种方式任选：

  1. **真云 TIMER → 函数② 回调后端**：在函数② 的环境变量里配置
     `CALLBACK_URL`（后端公网扫描地址，如 `https://<后端>/api/internal/badges/scan`）、
     `SCHEDULE_TOKEN`（与后端 `.env` 相同）、`CALLBACK_TIMEOUT_SECONDS`（可选，默认 25）。
     TIMER 触发时函数② 识别为定时器事件后 POST 一次后端；未配置 `CALLBACK_URL` 时只判定不回调；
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

- **连续天数口径**：今天无记录不算断签（从昨天往回数）；连续区间起点不变，
  同一连续期只颁一条；勋章门槛 1–365 可调（管理员端修改后立即按新门槛补发）。
- **免费额度**：两个函数与定时触发器均处在 FunctionGraph 免费额度内，未开通任何付费套餐；
  控制台资源截图见 `云资源要求/`。
- **手工触发与定时触发一致**：两者都走 `/api/internal/badges/scan`，同一函数、同一判定；
  重复触发不产生第二条勋章。

---

## 九、演示数据复位

演示/录屏前需要把数据恢复到标准状态（当天 4 个完整周、连续 7 天含今天、勋章已颁）。
提供两个脚本，按需要选择：

| 脚本 | 用途 | 会动什么 |
|---|---|---|
| `scripts/reset_demo_min.ps1` | **日常演示前用（推荐）** | 重跑 seed（只重建 `[DEMO]` 任务与记录）、补今日连续学习记录、清 `demo6_s03` 旧勋章、补发勋章；**不删除**学生自己的任务/记录、**不动**其他学生勋章、勋章规则与科目 |
| `scripts/reset_demo.ps1` | 彻底重来（谨慎） | 在最小化基础上，额外**删除所有非 `[DEMO]` 任务及其记录**、**删除全部勋章**、把勋章门槛改回 7 天 |

```powershell
# 日常（最小化，推荐；重置演示账号密码为输入的演示密码）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo_min.ps1

# 彻底重来（会清除非种子数据，确认无误再用）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset_demo.ps1
```

- 两个脚本都可加 `-SkipSeed`（不重建种子数据，只补今日记录与勋章）与 `-SkipScan`（不触发扫描）；
- 脚本默认的 MySQL 客户端路径是开发机路径 `D:\study-time-env\MySQL\...\mysql.exe`，
  若本机不同请加参数指定：`-MysqlExe "C:\你的\mysql.exe"`；
- 需要 MySQL、API 与替身处于运行状态（脚本会检查端口并提示）。

---

## 十、常见问题

| 现象 | 处理 |
|---|---|
| API 启动即退出 | 先确认 MySQL 已启动、`backend\.env` 存在且账号密码正确 |
| 页面百分比显示「统计暂不可用」 | 云函数/替身不可用：stub 模式检查 9101 是否在跑；sdk 模式检查 AK/SK 与函数部署 |
| 登录失败 | 密码是 seed 时自己输入的；忘记可重跑 `seed_demo.py` 重新设定 |
| 4 人班看不到汇总 | 设计如此（小班保护）：人数 < 5 只显示静默提示与班级名单 |
| 演示时今日数据为 0、勋章不对 | 跨天了：重跑 `scripts\reset_demo_min.ps1`（最小化，不动其他数据） |
| 点击开始专注提示 403「演示模式未启用」 | 演示模式默认关闭：`backend\.env` 设 `FOCUS_DEMO_MODE=true` 并重启 API；页面还需 `frontend\.env.local` 设 `VITE_FOCUS_DEMO_MODE=true` 并重启 Vite |
| 演示模式完成但没有学习记录 | 设计如此：演示会话不写 `study_records`，不计入统计、勋章与提醒 |
| 旧库升级后报 503（缺列/约束） | 补齐 `tasks.recurring`、`focus_sessions.is_test`、`chk_focus_minutes`（见 4.1 说明） |
| 定时触发没有回调 / 没有颁奖 | 真云：函数② 配 `CALLBACK_URL` + `SCHEDULE_TOKEN`；本机：运行 `scripts/register_daily_scan_task.ps1` |

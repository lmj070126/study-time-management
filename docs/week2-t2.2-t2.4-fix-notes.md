# 第 2 周 T2.2 / T2.4 修复说明

日期：2026-12-14　范围：截图《实际执行顺序》第 2 周两项（T2.2、T2.4）
项目：学生学习时间管理与效率分析系统（FastAPI + Vue + MySQL + 华为云 FunctionGraph）

## 1. 任务与完成标准对账

| 编号 | 任务 | 完成标准（截图原文） | 本次结论 |
|---|---|---|---|
| T2.2 | 修复华为云 SDK / 云调用超时配置 | 超时后正确返回失败提示，不显示错误统计 | 已完成并实测：超时/500/坏响应统一降级为 503「统计暂不可用」，响应体不含任何分钟、占比数字 |
| T2.4 | 修复 180 分钟提醒并发问题 | 同一学生、同一天只提示一次 | 已完成并实测：8 线程并发仅 1 次 `should_remind=true`，`daily_reminders` 仅 1 行，竞争失败方也返回 `already_reminded=true` |

> 说明：`docs/milestone-2-acceptance.md`（2026-12-04 回填）曾记录这两项“通过”。
> 本次以当前代码与真实 MySQL/替身重新核对，补齐了此前缺失的**超时专项测试**与
> **提醒并发测试**，并加固了并发竞争失败时的返回字段；核心幂等与降级链路保持不变。

## 2. T2.2 改了什么

### 2.1 线上云客户端 `backend/app/cloud_client.py`

- 超时统一由环境变量 `CLOUD_TIMEOUT_SECONDS` 控制（默认 3 秒）；配置缺失、为空、
  非法字符串或非正数时回落到默认 3 秒，避免 `float()` 抛 `ValueError` 变成 500，
  而不是走统一的降级分支。
- 超时单独识别：`urllib` 超时通常包成 `URLError(reason=TimeoutError/socket.timeout)`，
  现统一转成 `CloudUnavailable("云函数响应超时（Ns）")`；其余网络错误给出明确原因。

  > 12-19 复审更正：上面这条在当时**并未真正生效**。真实 urllib 超时直接抛 `TimeoutError`，
  > 不进 `URLError` 分支，实际输出是 `timed out`。已在第 8.1 节修复，此处保留原文以便对照。
- 缺 URL、非 200、坏 JSON、`state != "ok"`、缺 `subjects` 均抛 `CloudUnavailable`。
- 路由层 `backend/app/analytics.py::subject_ratio` 捕获后返回
  `503 {"detail": "统计暂不可用"}`，响应不包含 `subjects`、`total_minutes`
  （该路由逻辑原有，本次由测试固化）。

### 2.2 华为云 SDK 脚本 `cloud/subject_ratio/deploy.py`、`verify_cloud.py`

- 华为云 SDK 默认超时为 `(60s 连接, 120s 读取)`，部署/自检脚本在网络异常时会挂很久。
- 两个脚本的 `IamClient` / `FunctionGraphClient` 现显式设置
  `HttpConfig.timeout = (HW_CONNECT_TIMEOUT 默认 5s, HW_READ_TIMEOUT 默认 30s)`，
  可用环境变量覆盖；超时由 SDK 抛异常、脚本以非零退出码结束。
- 注意：后端线上调用云函数走的是 `cloud_client.py` 的 HTTP 客户端（urllib），
  不是华为云 SDK；SDK 超时配置作用于部署与自检脚本，两处均已覆盖。

### 2.3 测试

- 新增 `tests/test_cloud_client_timeout.py`：10 条离线 mock 用例，覆盖未配置 URL、
  超时（URLError 包裹与直接 TimeoutError）、HTTP 500、坏 JSON、契约错误、缺 subjects、
  成功返回，以及非法/空超时配置回落默认值。
- 新增 `tests/test_subject_ratio_degradation.py`：真实 MySQL + 本地替身 9101，
  直接调用路由函数（绕过登录，鉴权由教师 403 用例覆盖）：
  - 替身 `error`（HTTP 500）→ 503「统计暂不可用」，无统计字段；
  - 替身 `slow`（延迟 6s，后端 3s 超时）→ 503「统计暂不可用」；
  - 替身 `ok` → 正常返回 `source=cloud` 载荷。
- `tests/test_week2_regression.py` 新增
  `test_cloud_slow_timeout_returns_degraded_message_without_numbers`，
  供 HTTP 端到端回归在环境齐备时运行（后端超时 ≥ 替身延迟时自动 skip）。

## 3. T2.4 改了什么

### 3.1 服务端 `backend/app/reminders.py`

- “只提示一次”仍由数据库唯一键
  `uk_daily_reminder(student_id, study_date, reminder_type)` 与
  `INSERT ... ON DUPLICATE KEY UPDATE id = id` 保证，不依赖内存变量或前端去重。
- 修正并发竞争失败方的返回字段：原逻辑 `already_reminded = already or created`，
  在“另一个并发请求刚插入、本请求事务快照尚未读到该行”时会返回 `already_reminded=false`。
  现改为：

  ```python
  reminded = already or created or (insert_attempted and not created)
  ```

  竞争失败（插入命中唯一键、`rowcount != 1`）也返回 `already_reminded=true`；
  `should_remind` 仍只在本次真正插入（`rowcount == 1`）时为 `true`，
  因此前端不会重复弹休息横幅。
- 前端 `frontend/src/components/StudentFocus.vue` 只在 `should_remind === true`
  时显示横幅，第二次检查返回 `false` 即不弹，无需改动。

### 3.2 测试

- 新增 `tests/test_reminder_concurrency.py`：直连真实 MySQL、每个线程独立 Session，
  用 `threading.Barrier` 让 8 个请求同时跨过 180 分钟阈值：
  - 恰好 1 个响应 `should_remind=true`；
  - 全部响应 `already_reminded=true`；
  - `daily_reminders` 中该学生当天该类型恰好 1 行；
  - 另含串行两次检查只提示一次的用例。
- 串行 HTTP 幂等由既有 `tests/test_reminder_api.py` 覆盖（需后端 + demo 登录）。

## 4. 本次实测结果（2026-12-14，本机 Windows + MySQL 8 + 替身 9101 + API 8000）

语法检查：7 个改动文件 `py_compile` 全部通过（exit 0）。

联合测试命令与结果：

```powershell
cd D:\desktop\study-time-management
.\.venv\Scripts\python.exe -m unittest `
  tests.test_cloud_client_timeout `
  tests.test_subject_ratio_degradation `
  tests.test_reminder_concurrency `
  tests.test_badge_reminder_rules -v
# Ran 34 tests in 3.319s — OK
```

关键实测日志：

- 替身 `error`：`科目占比云函数不可用 ... reason=云函数网络错误：Internal Server Error` → 路由 503。
- 替身 `slow`：`reason=timed out`（后端 3s 先于替身 6s 延迟超时）→ 路由 503。
- 并发：`test_concurrent_checks_remind_exactly_once ... ok`（8 线程、库内 1 行）。
- 纯函数回归 `test_badge_reminder_rules` 19 条全部通过，未影响勋章/提醒判定口径。

未跑项（如实说明）：

- HTTP 端到端 `tests/test_week2_regression.py`、`tests/test_reminder_api.py`
  需要 demo 账号登录口令（环境变量 `DEMO_PASSWORD`），本次未知口令未执行；
  其覆盖的降级与幂等行为已由上述路由级 / DB 级测试在真实 MySQL 与替身下验证。
- `deploy.py` / `verify_cloud.py` 的 SDK 超时为代码配置，本机无华为云 AK/SK，
  未发起真实云端调用；可用 `python cloud\subject_ratio\deploy.py --dry-run` 验证打包。

## 5. 如何复现

前置：MySQL 3306、后端 8000、云函数替身 9101。

```powershell
# 1) MySQL（若未注册服务且未运行）
Start-Process D:\mysql8\mysql-8.0.44-winx64\bin\mysqld.exe `
  -ArgumentList '--defaults-file=D:\mysql8\my.ini' -WindowStyle Hidden

# 2) 云函数替身（窗口 A）
cd D:\desktop\study-time-management\cloud\subject_ratio
..\..\.venv\Scripts\python.exe local_stub.py --port 9101

# 3) 后端（窗口 B）
cd D:\desktop\study-time-management
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend `
  --host 127.0.0.1 --port 8000

# 4) 离线 + 真实 MySQL/替身测试（无需 DEMO_PASSWORD）
cd D:\desktop\study-time-management
.\.venv\Scripts\python.exe -m unittest `
  tests.test_cloud_client_timeout `
  tests.test_subject_ratio_degradation `
  tests.test_reminder_concurrency -v

# 5) HTTP 端到端回归（需 demo 账号口令）
$env:DEMO_PASSWORD = '<demo 账号密码>'
.\.venv\Scripts\python.exe -m unittest tests.test_week2_regression tests.test_reminder_api -v
```

## 6. 边界与未做

- 未修改数据库 schema：`daily_reminders` 唯一键已存在于 `scripts/schema.sql`，
  并发测试通过也间接确认当前库的唯一键生效。
- 未改前端；T2.4 的“只提示一次”由后端 `should_remind` 与唯一键保证。
- 本次只处理截图第 2 周的 T2.2、T2.4；T1.5、T3.1/T3.4、T4.3/T4.4/T4.5 未改动。
- 验证用的 MySQL（3306）、后端（8000）、替身（9101）为本次手动启动，
  如不再需要可按端口结束对应进程。

## 7. 改动文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/cloud_client.py` | 修改 | 超时配置兜底、超时分类、统一 CloudUnavailable |
| `backend/app/reminders.py` | 修改 | 并发竞争失败方 `already_reminded` 准确返回 |
| `cloud/subject_ratio/deploy.py` | 修改 | 华为云 SDK 显式超时 |
| `cloud/subject_ratio/verify_cloud.py` | 修改 | 华为云 SDK 显式超时 |
| `tests/test_cloud_client_timeout.py` | 新增 | 云客户端离线超时/失败 10 条 |
| `tests/test_subject_ratio_degradation.py` | 新增 | 路由级 error/slow/ok 降级 3 条 |
| `tests/test_reminder_concurrency.py` | 新增 | 真实 MySQL 提醒并发幂等 2 条 |
| `tests/test_week2_regression.py` | 修改 | 新增 slow 超时端到端用例 |

## 8. 2026-12-19 复审补充（上一版遗留的真实缺陷）

上一版的测试全绿，但两条链路都只在 mock 或单轮并发下验证，真实环境里各有问题。

### 8.1 T2.2：真实超时的错误分类是错的

用真实 HTTP 服务（非 mock urlopen）实测旧代码，`CLOUD_TIMEOUT_SECONDS=1.5`：

| 场景 | 旧消息 | 问题 |
|---|---|---|
| 慢响应 8s | `timed out` | 没有"超时"二字、没有配置值。真实 urllib 超时直接抛 `TimeoutError`，不进 `URLError` 分支，所以那行专门写的"云函数响应超时（Ns）"**从未被执行**。 |
| 真实 500 | `云函数网络错误：Internal Server Error` | `HTTPError` 是 `URLError` 子类，先被网络分支吃掉；`response.status != 200` 那行是死代码。 |
| 返回 HTML | `Expecting value: line 1 column 1 (char 0)` | 直接暴露 `JSONDecodeError` 原文，运维看不懂。 |

修复：`HTTPError` 先于 `URLError` 捕获并报 `云函数返回 HTTP <code>`；`TimeoutError/OSError` 分支内再判一次超时（覆盖"连上之后读响应体超时"这条路径）；JSON 解析失败统一报"云函数返回体不是合法 JSON"。状态码判断移出 `with`，不再依赖死代码。

### 8.2 T2.4：并发下"只提示一次"在接口层是假的

旧实现用 `INSERT ... ON DUPLICATE KEY UPDATE id = id`，再以 `rowcount == 1` 判断"本次是首次"。压测 30 轮 × 8 线程：

```text
修复前：rounds=30 bad_rounds=29  每轮 fired=5  rows=1
修复后：rounds=30 bad_rounds=0   每轮 fired=1  rows=1
```

原因是 SQLAlchemy 的 MySQL 连接默认带 `CLIENT_FOUND_ROWS`，命重复时的 no-op 更新返回的是**匹配行数 1**，不是 0，于是同一批并发请求里有 5 个都认为自己是首次提示——数据库只有一行，但前端会收到 5 个 `should_remind=true`，横幅重复弹。单轮测试当时恰好只剩 1 个命中，属于运气。

修复：不再依赖 `rowcount`。改用 `SAVEPOINT` 包住裸 `INSERT`，捕获 `IntegrityError` 且错误码为 1062（唯一键冲突）即判定"对端已写"，`created=False`；其它完整性错误继续上抛走 503。

### 8.3 新增/修改的测试

| 文件 | 变化 |
|---|---|
| `tests/test_cloud_client_real_http.py` | 新增 4 条：真实慢响应（断言耗时 < 3s、消息含"超时"与"0.8s"）、真实 500（消息含 `HTTP 500` 且不含"网络错误"）、真实 HTML（消息含 `JSON`）、真实成功 |
| `tests/test_reminder_concurrency.py` | 新增 `test_repeated_rounds_each_fire_exactly_once`：连续 10 轮 × 8 线程，逐轮断言 `fired==1` 且库内 1 行 |

### 8.4 本次实测（2026-12-19，本机 MySQL 8 + 本地替身 9101）

```text
tests.test_cloud_client_timeout        10 tests OK
tests.test_cloud_client_real_http       4 tests OK
tests.test_reminder_concurrency         3 tests OK
tests.test_subject_ratio_degradation    3 tests OK（替身 9101）
tests.test_badge_reminder_rules        19 tests OK
```

路由层日志已变为可读原因：

```text
科目占比云函数不可用 student=10 reason=云函数返回 HTTP 500
科目占比云函数不可用 student=10 reason=云函数响应超时（3s）
```

### 8.5 环境修复（非业务改动）

`.venv/pyvenv.cfg` 原来指向已被回收的沙箱 Python 基座（`fa694f...`，3.13.18），导致 `.venv\Scripts\python.exe` 无法启动。已改为当前基座（`443d029c...`，3.13.16），站点包未动，`sqlalchemy 2.1.9` 等依赖可正常导入。

## 9. 2026-12-19 同步最新 main 后重做（PR #32）

上一版分支基于 `8811f30`，而远端 `main` 已前进到 `7ff4b0a`（合入 #30 / #31，新增 `CLOUD_MODE` 的 stub/sdk/auto 双通道与 `cloud/daily_scan`），PR #32 一度是 `mergeable_state=dirty`。本次按最新 main 重做，仍是**一个提交**（`bcd1fa2`），11 文件 +1075 −22，PR #32 现为 `clean`。

### 9.1 新增的一处修复：真云 SDK 通道没有应用超时

远端 `_invoke_sdk` 调 `FunctionGraphClient` 时没有传 `HttpConfig`，SDK 默认超时是 **(60s 连接, 120s 读取)**。也就是说任务书里「真实华为云 SDK 调用没有应用超时配置」这一条在远端依旧成立，而且比 HTTP 通道更严重：网络异常时后端接口会挂两分钟。

修复：`_sdk_client` 显式构造 `HttpConfig`，超时改为 **5s 连接 / 30s 读取**，可用 `HW_CONNECT_TIMEOUT_SECONDS` / `HW_READ_TIMEOUT_SECONDS` 覆盖，非法或非正数回落默认。客户端实例按 `(project_id, region)` 缓存，所以超时在首次建 client 时生效，运行期改环境变量需清 `_SDK_CLIENTS`。

### 9.2 适配远端重构的改动

| 项 | 旧实现 | 现实现 |
|---|---|---|
| 超时解析 | `float(os.getenv(...))`，配置写错直接 `ValueError` → 500 | `_positive_float()`，缺失/空白/非法/非正数回落默认 |
| 超时判断 | 无 | `_is_timeout()` 统一判 `socket.timeout` / `TimeoutError` |
| HTTP 异常 | `HTTPError` 被 `URLError` 分支吃掉 | `HTTPError` 先接，报 `云函数返回 HTTP <code>` |
| 响应体 | `json.loads` 裸抛 | 解码/解析失败统一报「不是合法 JSON」 |
| 测试 | 依赖 `DEFAULT_TIMEOUT_SECONDS` | 断言字面量 3.0；用例显式 `CLOUD_MODE=stub` |

### 9.3 本次验证

```text
python -m unittest tests.test_cloud_client_timeout tests.test_cloud_client_real_http \
  tests.test_reminder_semantics tests.test_reminder_concurrency \
  tests.test_subject_ratio_degradation tests.test_badge_reminder_rules
Ran 46 tests ... OK
```

其中新增 2 条 SDK 用例：默认超时为 (5, 30)、环境变量覆盖且非法值回落。剩余未覆盖与第 6 节一致：真实华为云调用需要 AK/SK，HTTP 端到端用例需要 `DEMO_PASSWORD`。


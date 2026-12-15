# 函数②：每日定时扫描（T3.1）

本文件说明「连续 7 日学习」这条链路的云端部分：函数做什么、契约怎么定、
怎么部署、定时触发器怎么配、以及第 3 周踩到的两个硬坑。

## 1. 为什么这样分工

| 角色 | 职责 | 位置 |
|---|---|---|
| 云函数② `study-time-daily-scan` | 只做**判定**：给定「学生 + 有记录的本地日期」算出连续天数、是否该颁、以及幂等用的 `scan_id` / `digest` | 华为云 FunctionGraph |
| 后端 `/api/internal/badges/scan` | **取数与落库**：按 UTC+8 自然日取记录 → 调云函数 → 按唯一键写入 | `backend/app/scheduled.py` |
| 定时触发器 | 每天北京时间 01:00 触发云函数②；函数再回调后端扫描入口 | 函数② 的 TIMER 触发器 |

这样切的原因很实际：FunctionGraph 在公网，连不到本机 `127.0.0.1:3306` 的 MySQL。
云端负责"什么时候扫、按什么规则判定"，数据库写入留在后端，两边用同一个
`scan_id` 对齐，所以「定时触发与手工触发结果一致」是可核对的——不是靠口头保证，
而是两者的 `digest` 完全相同。

**每日定时颁奖的完整链路**（T3.1 修复）：

1. 华为云 TIMER 每天 01:00 触发函数②，事件里只有时间与触发器信息、**不带学生数据**；
2. 函数② 识别出这是定时器原始事件且配置了 `CALLBACK_URL`，就 POST 一次
   `{"trigger": "timer", "as_of": "<业务日>"}` 到后端 `/api/internal/badges/scan`
   （带 `X-Schedule-Token`）；
3. 后端从 MySQL 取真实记录，调用同一个函数② 做判定（这次事件带 `records`，
   函数不会再次回调，没有递归）；
4. 后端按 `user_badges` 唯一键 `(student_id, badge_rule_id, streak_start_date)` 落库，
   重复触发只保留一条。

函数② 需要三个环境变量才能打通第 2 步：

| 变量 | 说明 |
|---|---|
| `CALLBACK_URL` | 后端扫描地址，例如 `https://<后端公网地址>/api/internal/badges/scan` |
| `SCHEDULE_TOKEN` | 与后端 `.env` 相同的共享令牌（≥16 字符） |
| `CALLBACK_TIMEOUT_SECONDS` | 可选，默认 25 |

未配置 `CALLBACK_URL` 时函数只做判定、返回 `dispatch.status=skipped`，不影响其它功能。
本机演示时后端在 `127.0.0.1`，公网函数访问不到，可用本机计划任务代替第 1 步：
`scripts\register_daily_scan_task.ps1` 会注册每天 01:00 调用
`scripts\run_daily_scan.py --trigger timer` 的任务（走的是同一个后端入口）。

## 2. 接口契约

请求（全部字段可选）::

```json
{
  "as_of": "2026-12-04",
  "time": "2026-12-04T01:00:00+08:00",
  "trigger_type": "TIMER",
  "trigger": "timer",
  "required_days": 7,
  "records": [{"student_key": "1", "recorded_dates": ["2026-11-28", "..."]}],
  "awarded_start_dates": {"1": ["2026-11-28"]}
}
```

- `student_key` 是化名（后端传学生 id 的字符串形式），云端不接触姓名与分钟数；
- `recorded_dates` 是该学生**截至业务日**有记录的本地日期（T3.1 修复后传全部历史日期，
  不再只传最近 7 天；连续超过 7 天时起点才不会每天后移）；
- `awarded_start_dates` 是已颁发过的连续起点，命中即 `skip_existing`。

响应::

```json
{
  "state": "ok",
  "function": "study-time-daily-scan",
  "trigger": "timer",
  "scan_id": "scan-2026-12-04",
  "core": {
    "schema_version": "1.0",
    "as_of": "2026-12-04",
    "window": {"start_date": "2026-11-28", "end_date": "2026-12-04",
               "days": 7, "timezone": "UTC+08:00"},
    "required_days": 7,
    "decisions": [
      {"student_key": "1", "streak_days": 7,
       "streak_start_date": "2026-11-28", "eligible": true, "action": "award"}
    ]
  },
  "digest": "79462b6d…",
  "summary": {"students": 3, "eligible": 1, "to_award": 1, "skipped_existing": 0},
  "dispatch": {"mode": "noop", "target": null, "status": "skipped"},
  "elapsed_ms": 12
}
```

`digest` 只覆盖 `core`（不含触发源与耗时），所以定时事件与手工事件在同一批数据下
必然得到同一个值；`scan_id` 只由业务日决定，同一轮扫描天然对齐。

## 3. 部署

```powershell
$env:HW_AK = "<access key>"; $env:HW_SK = "<secret key>"
$env:HW_REGION = "cn-north-4"; $env:NO_PROXY = "*"

.\.venv\Scripts\python.exe cloud\daily_scan\deploy.py --dry-run   # 打包 + 本地判定冒烟
.\.venv\Scripts\python.exe cloud\daily_scan\deploy.py             # 建/更新函数 + 建触发器
.\.venv\Scripts\python.exe cloud\daily_scan\verify_cloud.py --runs 3
```

- 函数不存在则创建（Python 3.9 / 128 MB / 超时 15 s / 入口 `index.handler`）；
- 已存在只更新代码，同一份 zip 重复部署会返回 `409 FSS.0409`，视为"无需更新"；
- 部署坐标写入 `cloud/daily_scan/.deployed.json`（已 gitignore）；
- 自检也可先跑本地替身：`python cloud/daily_scan/verify_cloud.py --stub`。

## 4. 定时触发器：两个必须记住的坑

**坑一：`event_type_code` 必须写 `TIMER`（全大写）。**

写成 `Timer` 时平台的表现是：创建成功、状态 `ACTIVE`、参数用 API 读回完全正常，
但调度器从不触发，监控里连调用尝试都没有（`fail_count` 也是 0）。排查时极易误判成
"触发器没问题，是函数没跑"。第 3 周为此浪费过一轮时间，对照实验如下：

| event_type_code | 表达式 | 观察窗口 | 监控桶值 | 结论 |
|---|---|---|---|---|
| `Timer` | `0 */1 * * * ?` | 10 分钟 | 无增长 | 未触发 |
| `Timer` | `CRON_TZ=Asia/Shanghai 0 */1 * * * *` | 170 s | 无数据 | 未触发 |
| `Timer` | `@every 1m` | 170 s | 无数据 | 未触发 |
| `TIMER` | `CRON_TZ=Asia/Shanghai 0 */1 * * * *` | 180 s | 有调用 | **触发成功** |

**坑二：已创建的 TIMER 触发器不能改 `schedule`。**

换节奏只能删除重建（`FSS.1153 Trigger metadata cannot be updated currently`）。
`deploy.py` 因此会先比对写法，不一致就删旧重建。

其它注意点：

- 用 `CRON_TZ=Asia/Shanghai` 显式钉住时区，不依赖区域默认时区；
- 6 段写法「秒 分 时 日 月 星期」，`Rate` 类型不接受裸数字（`FSS.1109`）；
- 同一函数可以并存多个 TIMER 触发器；新建第二个时接口可能报 `APIGW.0106`
  但触发器已建成，**一律以列出结果为准**；
- 监控统计是滚动 5 分钟桶，旧桶会滚出，累计值不能当累计用。

当前生产配置：

| 项目 | 取值 |
|---|---|
| 触发器 id | `3b9d6405-ecbd-46a2-9b4f-c0badfb9c4a7` |
| 名称 | `daily-scan-0100` |
| 表达式 | `CRON_TZ=Asia/Shanghai 0 0 1 * * *` |
| 附加信息 | `{"task": "streak_scan", "source": "timer"}` |

## 5. 触发与验证

后端入口（机器对机器，用共享令牌，不走 JWT）：

```powershell
$env:SCHEDULE_TOKEN = "<≥16 字符>"
.\.venv\Scripts\python.exe scripts\run_daily_scan.py --trigger timer
.\.venv\Scripts\python.exe scripts\run_daily_scan.py --trigger manual --dry-run
```

- 令牌缺失或长度不足 16 时，入口整体返回 503「调度入口未配置」；
  令牌不对返回 401「调度令牌无效」；
- 云端不可用（超时、500、返回体不合契约）返回 503「扫描暂不可用」，**不写库**；
- 重复扫描不新增记录：`user_badges` 的唯一键
  `(student_id, badge_rule_id, streak_start_date)` 是最后一道兜底。

第 3 周真云自检结果（`verify_cloud.py --runs 3`，全部 PASS）：

```
[timer/empty]   scan-2026-12-04 digest=682f843cebc79603  学生=0 应颁=0
[manual/empty]  scan-2026-12-04 digest=682f843cebc79603  学生=0 应颁=0
[timer/records] scan-2026-12-04 digest=79462b6daf36cdd6  学生=3 应颁=1
[manual/records]scan-2026-12-04 digest=79462b6daf36cdd6  学生=3 应颁=1
[manual/already-awarded] digest=4850c3971f5bfda8 应颁=0 跳过=1
时延 3 次：最小 336 ms / 中位 338 ms / 最大 367 ms
```

## 6. 测试

```powershell
# 需要 MySQL、FastAPI、9102 替身同时运行
$env:DEMO_PASSWORD = "<demo 密码>"
.\.venv\Scripts\python.exe -m unittest tests.test_scheduled_scan -v
```

6 条用例：令牌拦截（401）、dry_run 不写库、首次扫描只写一条、重复扫描不新增、
云端 500 时 503 且不写库、定时与手工 digest 一致。用例自己造 7 天连续记录并清理，
可重复执行。

## 7. 第 4 周重新部署记录（新账号）

第 3 周的函数部署在账号 project `01a1f69240e77c938507f484e84dd463` 下。第 4 周接真云时换成
新账号（project `01a23e8a02167b89b24e948652c1d50d`），两个函数都需要重新创建：

| 项 | 函数① | 函数② |
|---|---|---|
| 函数名 | `study-time-subject-ratio` | `study-time-daily-scan` |
| URN | `urn:fss:cn-north-4:01a23e8a02167b89b24e948652c1d50d:function:default:study-time-subject-ratio:latest` | `urn:fss:cn-north-4:01a23e8a02167b89b24e948652c1d50d:function:default:study-time-daily-scan:latest` |
| 部署动作 | created | created |
| TIMER 触发器 | — | `ae45691c-e13d-458b-b33c-fa436c5fbb94`，ACTIVE，`CRON_TZ=Asia/Shanghai 0 0 1 * * *` |

真云自检（`verify_cloud.py --runs 3`）：

- 函数①：三例全 PASS，时延 415 / 477 / 2461 ms；
- 函数②：六项全 PASS（触发一致、连续 7 日、断签重算、幂等、已颁跳过），时延约 470 ms。

后端接真云不再需要 APIG 触发器，改为 SDK 直连，见 `docs/cloud-deploy.md` 第 6.1 节。
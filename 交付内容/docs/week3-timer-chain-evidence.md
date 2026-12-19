# T3.1 真实华为云定时触发 → 数据扫描 → 勋章落库：执行证据

日期：2026-12-19（UTC+8）　账号：project `01a1f69240e77c938507f484e84dd463`（cn-north-4）
被测函数：`study-time-daily-scan`（函数②）

这份记录回答一个问题：**华为云的定时触发器到点响之后，是不是真的把数据扫了一遍、
把该发的勋章写进了库，而且只写一条？** 下面的每一段都是当天的原始输出，不是推理。

## 1. 怎么把"云端定时"接到本机后端

函数② 在公网，连不到本机 `127.0.0.1:3306` 的 MySQL。T3.1 的补修给函数加了回调：

```
华为云 TIMER 事件（trigger_type=TIMER，不带 records）
   → 函数② notify_backend：POST <CALLBACK_URL>，头带 X-Schedule-Token
   → 后端 /api/internal/badges/scan：从 MySQL 取真实记录 → 调函数② 判定（CLOUD_MODE=sdk）
   → 按 user_badges 唯一键落库
```

为了当场取证，做了三件**临时**的事（验证后全部还原，见第 5 节）：

1. 在函数② 上**额外**建了一个每分钟的 TIMER 触发器 `probe-chain-1min`
   （`CRON_TZ=Asia/Shanghai 0 */1 * * * *`，`event_type_code=TIMER`），与原来的每日
   `daily-scan-0100`（`0 0 1 * * *`）并存，不改每日触发器；
2. 用一条临时隧道把本机 `127.0.0.1:8000` 映射成公网 HTTPS 地址，
   把 `/api/internal/badges/scan` 写进函数环境变量 `CALLBACK_URL`，同时写 `SCHEDULE_TOKEN`；
3. 后端以 `CLOUD_MODE=sdk` 启动（环境变量传给进程，不落盘），让它调的是真云函数②。

验证前先清理了勋章表（`DELETE FROM user_badges` → 0 行），并重跑种子数据，
让 `demo6_s03` 在 `2026-12-13 ~ 2026-12-19` 连续 7 天有记录（达门槛、尚未颁过）。

## 2. 时间线

| 时间（UTC+8） | 发生了什么 | 证据 |
|---|---|---|
| 12:12:53 | 创建探针触发器 `probe-chain-1min`（每分钟） | SDK 返回 trigger id `f3264639-b373-4e7f-a5d8-3b602ef5dda7` |
| 12:13:00 | **华为云 TIMER 第一次触发** → 函数② → 回调后端 → 真实数据扫描 → 落库 | 见 3.2、3.3 |
| 12:13:05 | 新勋章写入 `user_badges`：`demo6_s03`，连续起点 `2026-12-13` | 见 3.4（`awarded_at = 04:13:05.587793 UTC`） |
| 12:14:00 | 第二次定时触发：`应颁=0 新增=0 跳过=1` | 见 3.2 第 2 行 |
| 12:15:00 | 第三次定时触发：同上，库中仍是 1 行 | 见 3.2 第 3 行 |
| 12:15 之后 | 华为云函数监控统计出现调用记录 | 见 3.5（count=2，duration=4333 ms） |
| 12:16 左右 | 删除探针触发器、清空函数环境变量、关闭隧道、后端切回 stub | 见第 5 节 |

## 3. 原始输出

### 3.1 云上配置（验证时）

```
triggers:
 3b9d6405-ecbd-46a2-9b4f-c0badfb9c4a7  type=TIMER status=ACTIVE name=daily-scan-0100   schedule=CRON_TZ=Asia/Shanghai 0 0 1 * * * *
 f3264639-b373-4e7f-a5d8-3b602ef5dda7  type=TIMER status=ACTIVE name=probe-chain-1min   schedule=CRON_TZ=Asia/Shanghai 0 */1 * * * *

函数 user_data 键：['CALLBACK_TIMEOUT_SECONDS', 'CALLBACK_URL', 'SCHEDULE_TOKEN']
（CALLBACK_URL 指向临时隧道 https://6a0a8639ec0ac0.app.lhr.life/api/internal/badges/scan）
后端进程环境：CLOUD_MODE=sdk，HW_DAILY_SCAN_URN=urn:fss:cn-north-4:01a1f69240e77c938507f484e84dd463:function:default:study-time-daily-scan:latest
```

### 3.2 后端应用日志（uvicorn 的 logger 输出）

```
INFO:     连续扫描 trigger=timer scan_id=scan-2026-12-19 学生=10 应颁=1 新增=1 跳过=0 窗口=2026-12-13
INFO:     连续扫描 trigger=timer scan_id=scan-2026-12-19 学生=10 应颁=0 新增=0 跳过=1 窗口=2026-12-13
INFO:     连续扫描 trigger=timer scan_id=scan-2026-12-19 学生=10 应颁=0 新增=0 跳过=1 窗口=2026-12-13
```

读法：
- 第 1 行：10 个学生参与扫描，云端判定 1 人达标（`demo6_s03`），后端写入 1 条，跳过 0；
- 第 2、3 行：后面的每分钟触发，云端已判定这 1 人 `skip_existing`，新增 0、跳过 1 —— 幂等；
- `trigger=timer` 是这条扫描请求带来的触发源标记（函数② 回调时写入 body）。

### 3.3 uvicorn 访问日志（请求确实是回调进来的）

```
INFO:     127.0.0.1:59992 - "POST /api/internal/badges/scan HTTP/1.1" 200 OK
INFO:     127.0.0.1:60005 - "POST /api/internal/badges/scan HTTP/1.1" 200 OK
INFO:     127.0.0.1:60020 - "POST /api/internal/badges/scan HTTP/1.1" 200 OK
```

这三条 POST 是临时隧道的本地客户端转发进来的，源头是华为云函数② 的回调；
本机计划任务（01:00）与 `scripts/run_daily_scan.py` 都没有被手工执行。

### 3.4 数据库（落库结果）

验证前：

```
mysql> SELECT COUNT(*) FROM study_time_db.user_badges;
0
```

验证后：

```
mysql> SELECT ub.id, u.username, ub.streak_start_date, ub.streak_end_date, ub.awarded_at
    -> FROM user_badges ub JOIN users u ON u.id = ub.student_id ORDER BY ub.id;
+----+-----------+-------------------+-----------------+----------------------------+
| id | username  | streak_start_date | streak_end_date | awarded_at                 |
+----+-----------+-------------------+-----------------+----------------------------+
| 60 | demo6_s03 | 2026-12-13        | 2026-12-19      | 2026-12-19 04:13:05.587793 |
+----+-----------+-------------------+-----------------+----------------------------+
```

`awarded_at` 存的是 UTC，`04:13:05 UTC = 12:13:05 UTC+8`，正是第一次定时触发（12:13:00）
之后 5 秒落库；之后再触发两次，表里仍是这一行（`id=60`）。

### 3.5 华为云函数调用统计（SDK 读回）

```
count bucket 12-19 12:15 2.0
duration bucket 12-19 12:15 4333.0
```

调用统计按 5 分钟滚桶聚合、有 1~2 分钟延迟，只作"云端确实被调用"的旁证；
调用次数（定时器调用 + 后端 SDK 判定调用）与时间线一致。

## 4. 这次链路里三个角色的分工（对照代码）

| 角色 | 代码 | 这次实际做了什么 |
|---|---|---|
| 华为云 TIMER | 触发器 `probe-chain-1min` | 12:13 / 12:14 / 12:15 三次投递定时事件 |
| 函数② `index.py` | `notify_backend()` | 识别定时器原始事件 → POST 本机后端（带 `X-Schedule-Token`） |
| 后端 `scheduled.run_scan` | `_collect` → `invoke_daily_scan`（SDK）→ `_persist` | 取 10 个学生的真实记录 → 调函数② 判定 → `INSERT IGNORE` 写 1 条 |

## 5. 还原（采集完就做了，避免留下临时暴露面）

| 项 | 还原后的状态 |
|---|---|
| 探针触发器 `probe-chain-1min` | 已删除（列表中只剩 `daily-scan-0100`，ACTIVE） |
| 函数 user_data | 已清空（CALLBACK_URL / SCHEDULE_TOKEN / CALLBACK_TIMEOUT_SECONDS 全部移除） |
| 临时隧道 | 已关闭 |
| 后端 | 已切回 stub 模式重启 |
| `daily-scan-0100`（每日 01:00） | 未改动，仍 ACTIVE |
| `user_badges` | 保留本次真实颁发的 1 条（`id=60`） |

## 6. 要让"每天 01:00 的云端定时"长期生效，还需要什么

- 给函数② 配一个**长期可达**的 `CALLBACK_URL`（后端需有公网地址）；同时把 `SCHEDULE_TOKEN`
  与后端 `.env` 的值设成一致。本次用的临时隧道已失效，所以这个配置目前是清空状态；
- 本机演示（后端只在 127.0.0.1）仍由 Windows 计划任务 `StudyTimeDailyBadgeScan` 在 01:00
  调同一个后端入口（`scripts/run_daily_scan.py --trigger timer`），它和云端触发共用同一套判定与落库。

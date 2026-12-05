# 第 3 周（M3）验收记录

日期：2026-12-04　范围：T3.1–T3.5　计划工作量：9.5 人·日

## 1. M3 四条标准逐条对账

| # | 标准原文 | 结论 | 证据 |
|---|---|---|---|
| 1 | 6 人班班主任可见汇总与匿名榜，榜上只有化名与本周分钟，无姓名、无明细 | **通过** | `GET /api/classes/1/summary` 返回 4 个汇总数 + 科目构成；`/leaderboard` 每行仅 `rank/alias/minutes`；`tests/test_teacher_console.py` 9 条（含"响应用户名不出现"）；页面自动化 9 项，截图 `frontend/e2e/artifacts/teacher-class6.png` |
| 2 | 4 人班的个人分钟在任何接口与页面上都不出现；≥5 人班改参数也拿不到明细 | **通过** | 4 人班 `summary`/`leaderboard` 均 `suppressed=true`、`totals=null`、`entries=[]`；`tests/test_class_summary.py` 10 条（含"整个响应没有 minutes 键"、"带 include_details/expand/student_id 时响应完全相等"）；`test_09` 用真实停用学生证明阈值按有效学生数实时判定；页面截图 `teacher-class4.png` |
| 3 | 定时触发与手工触发结果一致；重复触发后勋章记录仍为 1 条 | **通过** | 真云 `verify_cloud.py --runs 3` 六项全 PASS：定时事件与手工事件 digest 相同（`682f843c…` 空扫描、`79462b6d…` 三批记录），重复触发 digest 与扫描号不变；`tests/test_scheduled_scan.py` 6 条，其中"重复扫描 inserted=0 且库中仍 1 行"；定时触发器 `3b9d6405-…`（`CRON_TZ=Asia/Shanghai 0 0 1 * * *`）已用同形探针证明到点真实触发 |
| 4 | 班主任、管理员、学生的跨角色越权请求全部返回 403 且无数据写入 | **通过** | `docs/week3-permission-matrix.md`：27 行 × 4 角色 = 108 次请求全部符合预期；其中被拒写操作 35 次，**35 次请求前后任务/学习记录/勋章行数完全不变**；矩阵由脚本按真实请求结果生成 |

四条全部通过。

## 2. 交付物

**云函数**

- `cloud/daily_scan/index.py`：函数② 判定本体（纯函数、无三方依赖）
- `cloud/daily_scan/deploy.py`：部署 + 建定时触发器（内置 `event_type_code=TIMER` 写法防呆）
- `cloud/daily_scan/verify_cloud.py`：五项自检（真云 / `--stub` 两用）
- `cloud/daily_scan/local_stub.py`：9102 替身，四模式
- 触发器：`daily-scan-0100`，`CRON_TZ=Asia/Shanghai 0 0 1 * * *`，状态 ACTIVE

**后端**

- `backend/app/scheduled.py`：`POST /api/internal/badges/scan`（令牌鉴权、云端判定、唯一键落库）
- `backend/app/class_analytics.py`：`GET /api/classes`、`/{id}/summary`、`/{id}/leaderboard`
- `backend/app/admin.py`：科目与勋章规则六个维护接口
- `backend/app/cloud_client.py`：新增 `invoke_daily_scan`
- `backend/app/badges.py`：`_load_rule` 提为公开的 `load_rule`

**前端**

- `TeacherWorkspace.vue`：班级看板（汇总 / 科目构成 / 匿名榜 / 周切换 / 小班静默）
- `AdminWorkspace.vue`：科目维护 + 勋章规则 + "不提供补记时长"常驻声明
- `App.vue`：三角色分流完整
- `e2e/teacher-pages.mjs`（9 项）、`e2e/admin-pages.mjs`（7 项）；两个 e2e 脚本支持 `E2E_CHANNEL`

**文档与脚本**

- `docs/cloud-daily-scan.md`、`docs/class-privacy.md`、`docs/teacher-console.md`、`docs/admin-console.md`
- `docs/week3-permission-matrix.md`（脚本生成）
- `scripts/run_daily_scan.py`（调度入口）、`scripts/permission_matrix.py`（矩阵执行器）

## 3. 验证结果

| 验证方式 | 命令 | 结果 |
|---|---|---|
| 后端全量 | `python -m unittest discover -s tests -t .` | **108 条通过**，133.9 s（第 2 周基线 71 条） |
| 越权矩阵 | `python scripts/permission_matrix.py --write-md ...` | 108 次请求全部符合预期 |
| 真云自检 | `python cloud/daily_scan/verify_cloud.py --runs 3` | 6 项 PASS，时延 336 / 338 / 367 ms |
| 本地替身自检 | `python cloud/daily_scan/verify_cloud.py --stub` | 同契约通过 |
| 学生端页面 | `npm run e2e:student` | 11 项通过 |
| 班主任端页面 | `npm run e2e:teacher` | 9 项通过 |
| 管理端页面 | `npm run e2e:admin` | 7 项通过 |
| 前端构建 | `npm run build` | 85 modules，183.00 kB |

## 4. 本周修掉的问题

1. **定时触发器创建成功但从不触发**：`event_type_code` 必须写 `TIMER`（全大写）；
   写 `Timer` 时状态 `ACTIVE`、参数可读回、监控里却一次调用都没有。四种写法对照见
   `docs/cloud-daily-scan.md` 第 4 节。
2. **TIMER 触发器不能改 schedule**（`FSS.1153`）：`deploy.py` 改为写法不一致就删旧重建。
3. **同一份 zip 重复部署返回 409 `FSS.0409`**：按"无需更新"处理，不当作失败。
4. **同步调用返回体没有信封**：必须读 `response.raw_content` 再解析。
5. **管理端测试残留科目**：用例改名后按原名校验清不掉，改为按 `[TEST]` 前缀清理。
6. **e2e 断言过宽**：`明细` 二字出现在说明文案里会被误判，改为断言"不存在可点击的明细入口"。
7. **页面数据竞态**：班主任端 e2e 在数据回来前就断言，改为等周区间出现再断言。

## 5. 已知边界

1. 后端仍经 9102 替身调用函数②（真云由 `verify_cloud.py` 单独验证）。要端到端走真云，
   需要一个 APIG 触发器或后端 SDK 通道，二者都会扩大依赖面，留待第 4 周决定。
2. "重复触发库中仍 1 行"的最终兜底是 `user_badges` 唯一键；本轮已用接口 + 数据库断言证明，
   但尚未做"定时器与手工同时触发"的并发压测（计划放第 4 周 T4.3）。
3. 云端配置截图（FunctionGraph 控制台的触发器页、监控页）需人工截图，脚本拿不到；
   触发器参数、状态与触发证据已以 API 读回与监控桶值形式留存。
4. 本账号（project `01a1f692…`）与交接文档记录的账号（`01a23f03…`）不是同一个，
   云端坐标以 `docs/cloud-daily-scan.md` 为准，交接文档表 2 已不可复现。

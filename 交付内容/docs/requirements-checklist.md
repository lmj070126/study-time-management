# 学生学习时间管理与效率分析系统——需求验收清单（第 4 周对账）

> 本表按需求原文逐条对账：状态、实现位置、验证证据。
> 第 1 周的准则原文保留在第三节之后的「原始验收准则」中，勾选为最终完成情况。

## 一、项目基本信息

- 项目编号：20
- 项目名称：学生学习时间管理与效率分析系统
- 开发形式：Web 应用
- 技术方案：Vue 3 + FastAPI + MySQL + 华为云 FunctionGraph
- 最终提交：源代码（附 README）、功能演示视频、AI 辅助使用记录

## 二、需求逐条对账

### R01 用户身份与权限

| 项 | 内容 |
|---|---|
| 要求 | 系统具有学生、班主任、管理员三种角色，登录后进入对应页面 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/auth.py`（JWT + 角色）、`frontend/src/App.vue`（按角色进入工作台，登录后默认学习总览） |
| 证据 | `tests/test_auth_integration.py`（5 条）；e2e 三端登录用例 |

### R02 学习任务管理

| 项 | 内容 |
|---|---|
| 要求 | 学生可创建、查看、修改、删除自己的任务，不得操作他人任务 |
| 状态 | ✅ 完成（另支持长期任务，见第 4 周补充） |
| 实现 | `backend/app/tasks.py`、`frontend/src/components/StudentTasks.vue` |
| 证据 | `tests/test_student_workspace_patch.py`（4 条）、`tests/test_week2_regression.py`（9 条）、`tests/test_long_term_tasks.py`（2 条） |

### R03 专注与休息计时

| 项 | 内容 |
|---|---|
| 要求 | 默认专注 25 分钟、休息 5 分钟；支持修改专注分钟数 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/focus.py`（`planned_minutes` 1–120、`rest_minutes` 0–60）；`StudentFocus.vue`：**推荐模式**（25 分钟 + 5 分钟休息倒计时）/ **自定义时长**（1–120，不休息）/ 测试模式（10 秒完成，演示用） |
| 证据 | `tests/test_focus_integration.py`、`tests/test_week4_concurrency.py::test_06/07`；e2e 学生端专注模式检查 |

### R04 专注记录

| 项 | 内容 |
|---|---|
| 要求 | 一次专注正常结束生成一条记录（科目、开始/结束时间、分钟数、自评 1–5）；取消或放弃不产生有效记录 |
| 状态 | ✅ 完成 |
| 实现 | `study_records` 表；`focus.py` complete（写记录）/ abandon（不写） |
| 证据 | `tests/test_focus_integration.py`（1 条完整流程，含放弃不产生记录） |

### R05 数据校验

| 项 | 内容 |
|---|---|
| 要求 | 分钟 > 0；结束时间晚于开始时间；自评 1–5 |
| 状态 | ✅ 完成 |
| 实现 | `scripts/schema.sql` 的 CHECK 约束（`chk_records_minutes` / `chk_records_rating` / `chk_records_time`）+ Pydantic 校验 |
| 证据 | 数据库约束 + `tests/test_focus_integration.py` 等 |

### R06 幂等与原子性

| 项 | 内容 |
|---|---|
| 要求 | 同一专注会话重复提交不重复加分钟；保存要么全部成功要么不产生记录 |
| 状态 | ✅ 完成 |
| 实现 | `study_records.focus_session_id` 唯一键；complete 事务提交（更新会话 + 插记录） |
| 证据 | `tests/test_week2_regression.py`、`tests/test_focus_concurrency.py` |

### R07 科目时长统计

| 项 | 内容 |
|---|---|
| 要求 | 同一天数学两段各 25 分钟，数学累计 50 分钟 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/analytics_metrics.py`（按分钟求和，不按条数） |
| 证据 | `tests/test_analytics_metrics.py`（4 条）、`tests/test_subject_ratio_metrics.py`（9 条） |

### R08 科目占比（云端计算）

| 项 | 内容 |
|---|---|
| 要求 | 占比 = 科目分钟 / 全部分钟；仅数学时 100%；由华为云函数计算并在页面展示 |
| 状态 | ✅ 完成 |
| 实现 | `cloud/subject_ratio/`（FunctionGraph）+ `backend/app/cloud_client.py`（stub/sdk 两种模式）+ `StudentAnalytics.vue`（标注「云端计算」） |
| 证据 | `tests/test_subject_ratio_metrics.py`、`cloud/subject_ratio/verify_cloud.py` 真云自检、e2e 学生端 |

### R09 学习周报

| 项 | 内容 |
|---|---|
| 要求 | 差值 = 本周总分钟 − 上周总分钟，允许为负 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/analytics.py` + `docs/weekly-report.md` |
| 证据 | `tests/test_weekly_report.py`（10 条）；e2e 学生端差值符号用例 |

### R10 连续学习勋章

| 项 | 内容 |
|---|---|
| 要求 | 连续 7 个自然日每日至少一条记录可获勋章；中断后重新计算 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/analytics_metrics.py`（`current_streak`）、`badges.py`、`scheduled.py`（扫描落库）、`StudentAnalytics.vue`（勋章区块与进度） |
| 证据 | `tests/test_badge_reminder_rules.py`（19 条）、`tests/test_badge_api.py`（4 条）、`tests/test_scheduled_scan.py`（6 条） |

### R11 休息提醒

| 项 | 内容 |
|---|---|
| 要求 | 一天累计达到 180 分钟提醒一次，之后继续学习不重复提醒 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/reminders.py`（`daily_reminders` 唯一键）+ 专注页休息横幅 |
| 证据 | `tests/test_reminder_api.py`（5 条）；e2e 学生端 |

### R12 小班隐私保护

| 项 | 内容 |
|---|---|
| 要求 | 班主任仅能看 ≥ 5 人所管班级汇总与允许的匿名榜，不得看个人明细；< 5 人不得展示班级个人分钟数；学生本人仍可看自己数据 |
| 状态 | ✅ 完成 |
| 实现 | `backend/app/class_analytics.py`（`PRIVACY_THRESHOLD=5`、`suppressed`）、`TeacherWorkspace.vue`（4 人班整页静默） |
| 证据 | `tests/test_class_summary.py`（10 条）、`tests/test_teacher_console.py`（10 条）；e2e 班主任端 |

### R13 匿名学习榜

| 项 | 内容 |
|---|---|
| 要求 | 允许展示时，匿名榜只显示化名与本周分钟，不显示真实姓名与个人明细 |
| 状态 | ✅ 完成（化名改为服务端哈希编号 `学生#四位数字`） |
| 实现 | `class_analytics.py::anonymized_names`（SHA-256 盐值取模，稳定且不可反查） |
| 证据 | `tests/test_teacher_console.py::test_02`（格式/稳定/唯一/不等于 users.alias）；e2e 班主任端 |

### R14 管理员功能

| 项 | 内容 |
|---|---|
| 要求 | 管理员维护科目及勋章规则，不得代学生补记学习时长 |
| 状态 | ✅ 完成（改勋章规则后立即按新门槛补发；无任何补记入口） |
| 实现 | `backend/app/admin.py`、`AdminWorkspace.vue` |
| 证据 | `tests/test_admin_console.py`（6 条）、`tests/test_teacher_console.py::test_08`、`tests/test_badge_rule_scan.py`；e2e 管理员端 |

### R15 云函数定时任务

| 项 | 内容 |
|---|---|
| 要求 | 每日一次定时触发器检查连续 7 日；手工触发与定时触发结果一致；同一连续周期重复触发只颁一次 |
| 状态 | ✅ 完成 |
| 实现 | `cloud/daily_scan/`（函数②）+ TIMER 触发器（`CRON_TZ=Asia/Shanghai 0 0 1 * * *`）+ `scheduled.py::run_scan`（定时/手工/改规则共用） |
| 证据 | `tests/test_scheduled_scan.py`（6 条）、`tests/test_week4_concurrency.py`（并发与重复触发）；`docs/cloud-daily-scan.md` 真云自检输出 |

### R16 下周预测（进阶）

| 项 | 内容 |
|---|---|
| 要求 | 用最近 4 个已结束完整周的平均分钟，按要求四舍五入；100/120/80/100 → 100 |
| 状态 | ✅ 完成 |
| 实现 | `analytics_metrics.build_forecast`（`math.floor(x+0.5)` 四舍五入） |
| 证据 | `tests/test_forecast.py`（13 条）；e2e 学生端预估用例（页面预估与导出文件一致） |

### R17 预测范围（进阶）

| 项 | 内容 |
|---|---|
| 要求 | 不得把当前未结束周计入最近 4 个完整周 |
| 状态 | ✅ 完成 |
| 实现 | `complete_week_windows`（只取已结束的完整周） |
| 证据 | `tests/test_forecast.py`；`docs/week4-forecast.md` |

### R18 周报导出（进阶）

| 项 | 内容 |
|---|---|
| 要求 | 周报仅含本人数据；4 人班学生仍能导出本人周报 |
| 状态 | ✅ 完成 |
| 实现 | `GET /api/analytics/weekly-report/export`（学生本人，教师/管理员 403） |
| 证据 | `tests/test_weekly_export.py`（12 条）；e2e 学生端导出 Excel |

### R19 导出一致性（进阶）

| 项 | 内容 |
|---|---|
| 要求 | 导出文件包含最近 4 周分钟、预测值、较上周差值，与页面一致 |
| 状态 | ✅ 完成（导出改为 Excel xlsx，带列宽，CSV 仍兼容） |
| 实现 | `analytics.py::_render_weekly_xlsx` / `_render_weekly_csv`（与页面同一数据源） |
| 证据 | `tests/test_weekly_export.py`；e2e 学生端（导出文件字节与页面预估一致） |

### R20 初始化数据

| 项 | 内容 |
|---|---|
| 要求 | 至少 1 个 6 人班与 1 个 4 人班，含学生、班主任、管理员与科目；6 人班准备最近 4 个完整周 100/120/80/100 可核对记录 |
| 状态 | ✅ 完成 |
| 实现 | `scripts/seed_demo.py`（幂等；按运行当天回溯生成） |
| 证据 | `scripts/verify_seed.py`；本 README 第四节 |

### R21 云资源

| 项 | 内容 |
|---|---|
| 要求 | 仅用华为云函数工作流免费额度，不开通付费套餐；访问密钥不提交仓库 |
| 状态 | ✅ 完成 |
| 实现 | 两个函数与 TIMER 触发器在免费额度内；`.env`、`.deployed.json` 均 gitignore |
| 证据 | `docs/cloud-deploy.md` 第 7 节（额度测算与截图说明）；仓库密钥扫描无实值 |

### R22 交付要求

| 项 | 内容 |
|---|---|
| 要求 | 源代码、README、功能演示视频、3 条 AI 辅助使用记录；进阶不少于 10 组输入与预期输出 |
| 状态 | ✅ 完成 |
| 实现 | 仓库源码 + `README.md`；视频 `交付内容/演示视频.mp4`（2 分 39 秒，2026-12-19 录制，8 项内容）；`docs/ai-usage.md`（3 条，含修改前后代码）；`docs/week4-test-cases.md`（≥10 组） |
| 证据 | 本仓库目录；交付物清单见 README 第一节 |

## 三、角色权限矩阵

| 操作 | 学生 | 班主任 | 管理员 |
|---|---|---|---|
| 创建本人学习任务 | 允许 | 禁止 | 禁止 |
| 修改本人任务 | 允许 | 禁止 | 禁止 |
| 修改他人学习记录 | 禁止 | 禁止 | 禁止 |
| 查看本人学习记录 | 允许 | 不适用 | 不适用 |
| 查看其他班级数据 | 禁止 | 禁止 | 禁止 |
| 查看符合人数要求的所管班级汇总 | 无班主任权限 | 允许 | 不作为默认权限 |
| 查看学生个人明细 | 仅本人 | 禁止 | 不作为默认权限 |
| 维护科目 | 禁止 | 禁止 | 允许 |
| 维护勋章规则 | 禁止 | 禁止 | 允许 |
| 代学生补记时长 | 禁止 | 禁止 | 禁止 |

## 四、四条必须通过的越权测试

- [x] P01 学生尝试修改另一学生记录：返回 403，不修改数据（`tests/test_permission_matrix.py`）
- [x] P02 学生尝试访问其他班级的受限数据：返回 403，不泄露数据（同上）
- [x] P03 班主任直接请求学生个人记录：返回 403，不返回个人明细（`tests/test_teacher_console.py::test_07`）
- [x] P04 管理员尝试代学生补记时长：返回 403，不产生新记录（`tests/test_permission_matrix.py`）

越权矩阵共 27 行 × 4 角色 = 108 次请求全部通过，见 `docs/week3-permission-matrix.md`。

## 五、第一周验收标准（最终状态）

- [x] 完成需求清单和角色权限矩阵
- [x] 创建数据库 ER 图和建表 SQL
- [x] 创建 6 人班与 4 人班初始化数据
- [x] 前端和后端可以正常启动
- [x] 学生、班主任、管理员均可登录
- [x] 四条越权测试通过
- [x] 学生可以创建任务并完成专注
- [x] 一次专注生成一条合规记录
- [x] 两次数学各 25 分钟，合计 50 分钟
- [x] 华为云 Hello World 函数调用成功
- [x] README 包含环境、依赖、初始化和启动命令
- [x] 仓库不存在明文密钥

## 六、最终交付核对

| 交付项 | 状态 | 位置 |
|---|---|---|
| 源代码 | ✅ | 本仓库（不含本地运行文件） |
| README（环境/依赖/初始化数据/启动命令） | ✅ | `README.md` |
| 功能演示视频 | ✅ | `交付内容/演示视频.mp4`（2 分 39 秒，2026-12-19 录制） |
| AI 辅助使用记录（3 条） | ✅ | `docs/ai-usage.md` |
| 进阶用例（≥10 组） | ✅ | `docs/week4-test-cases.md`（22 组） |
| 云端额度说明 | ✅ | `docs/cloud-deploy.md` 第 7 节 |
| 密钥不提交仓库 | ✅ | `.env`、`.deployed.json` 已 gitignore，扫描无实值 |

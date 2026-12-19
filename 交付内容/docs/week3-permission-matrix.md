# 第 3 周越权矩阵（T3.5）

本表由 `scripts/permission_matrix.py --write-md` 直接按真实请求结果生成，不是手抄；格子里的数字是实际返回的状态码。

| 资源 | 动作 | 接口 | 学生 | 班主任（本班） | 班主任（他班） | 管理员 |
|---|---|---|---|---|---|---|
| 任务 | 读自己的任务列表 | `GET /api/tasks` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 任务 | 新建任务 | `POST /api/tasks` | ✅ 201 | ✅ 403 | ✅ 403 | ✅ 403 |
| 任务 | 修改自己的任务 | `PATCH /api/tasks/99` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 任务 | 伪造任务 id 修改 | `PATCH /api/tasks/999999` | ✅ 404 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 读专注会话列表 | `GET /api/focus` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 读学习记录 | `GET /api/focus/records` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 开始一次专注 | `POST /api/focus/start` | ✅ 201 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 伪造会话 id 结束 | `POST /api/focus/999999/complete` | ✅ 404 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 伪造会话 id 放弃 | `POST /api/focus/999999/abandon` | ✅ 404 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 读学生统计总览 | `GET /api/analytics/overview` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 读个人周报 | `GET /api/analytics/weekly-report` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 记录 | 读科目占比（云端） | `GET /api/analytics/subject-ratio` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 汇总 | 读班级清单 | `GET /api/classes` | ✅ 403 | ✅ 200 | ✅ 200 | ✅ 200 |
| 汇总 | 读本班汇总 | `GET /api/classes/1/summary` | ✅ 403 | ✅ 200 | ✅ 403 | ✅ 200 |
| 汇总 | 读他班汇总 | `GET /api/classes/2/summary` | ✅ 403 | ✅ 403 | ✅ 200 | ✅ 200 |
| 汇总 | 读本班匿名榜 | `GET /api/classes/1/leaderboard` | ✅ 403 | ✅ 200 | ✅ 403 | ✅ 200 |
| 汇总 | 匿名榜带展开参数 | `GET /api/classes/1/leaderboard?include_details=true&student_id=1` | ✅ 403 | ✅ 200 | ✅ 403 | ✅ 200 |
| 汇总 | 不存在的班级 | `GET /api/classes/999999/summary` | ✅ 404 | ✅ 404 | ✅ 404 | ✅ 404 |
| 汇总 | 4 人班汇总（小班保护） | `GET /api/classes/2/summary` | ✅ 403 | ✅ 403 | ✅ 200 | ✅ 200 |
| 汇总 | 4 人班匿名榜（小班保护） | `GET /api/classes/2/leaderboard` | ✅ 403 | ✅ 403 | ✅ 200 | ✅ 200 |
| 勋章 | 读我的勋章 | `GET /api/badges` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 勋章 | 触发一次判定 | `POST /api/badges/evaluate` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 勋章 | 读今日提醒状态 | `GET /api/reminders/today` | ✅ 200 | ✅ 403 | ✅ 403 | ✅ 403 |
| 勋章 | 内部扫描无令牌 | `POST /api/internal/badges/scan` | ✅ 401 | ✅ 401 | ✅ 401 | ✅ 401 |
| 管理 | 读科目字典 | `GET /api/admin/subjects` | ✅ 403 | ✅ 403 | ✅ 403 | ✅ 200 |
| 管理 | 改勋章规则天数 | `PATCH /api/admin/badge-rules/1` | ✅ 403 | ✅ 403 | ✅ 403 | ✅ 200 |
| 管理 | 伪造代记时长接口 | `POST /api/admin/study-records` | ✅ 404 | ✅ 404 | ✅ 404 | ✅ 404 |

合计 **27 行 × 4 角色 = 108 次请求**，符合预期 108 次，不符 0 次。

其中被拒的写操作 35 次，**35 次在请求前后任务 / 学习记录 / 勋章行数完全不变**——拒绝不只是拒绝响应。

读法：✅ = 返回码与期望一致。403 表示角色不允许；404 表示对象不可见（不泄露存在性）；401 表示缺少内部调度令牌。

# 班主任端（T3.3）

需求文档三.2 与三.5：班主任看**班级汇总**与**匿名时长榜**，不碰个人明细，也不能写时长。
本文件说明页面、接口、以及"哪些事情根本做不到"。

## 1. 页面

登录后 `App.vue` 按角色分流：学生进学生工作台，班主任进 `TeacherWorkspace.vue`，
管理员仍是占位页（T3.4 处理）。班主任端只有一个页面「班级看板」，包含：

| 区块 | 内容 |
|---|---|
| 四张汇总卡 | 本周总时长、专注次数、人均时长、有记录人数 |
| 科目构成 | 各科目分钟 + 占比条，附"占比最高"提示 |
| 匿名时长榜 | 排名、化名、本周分钟；不可点击、不可下钻 |
| 周切换 | 本周 / 上周，两个区块同时刷新 |

页面在有效学生数 < 5 时**整页静默**：只渲染一个「人数不足，暂不展示」的面板，
汇总卡、科目构成、匿名榜都不渲染（不是"渲染了再隐藏"）。

页面上没有任何「明细」「展开」「查看学生」的按钮或链接，匿名榜每一行也不是链接——
`frontend/e2e/teacher-pages.mjs` 会断言这两点。

## 2. 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/classes` | 按角色过滤的班级清单（班主任只见自己的班，管理员全部，学生 403） |
| GET | `/api/classes/{id}/summary` | 班级周汇总，< 5 人静默 |
| GET | `/api/classes/{id}/leaderboard` | 匿名榜，< 5 人静默 |

匿名榜响应（本周真实数据）：

```json
{
  "scope": "class",
  "class_id": 1,
  "class_name": "DEMO-Class-6",
  "week": {"kind": "current", "start_date": "2026-11-30",
           "end_date": "2026-12-06", "timezone": "UTC+08:00"},
  "privacy": {"threshold": 5, "student_count": 6, "anonymized": true,
              "reason": "榜单只含化名与本周分钟，不含姓名、学号与科目明细"},
  "suppressed": false,
  "message": null,
  "entries": [
    {"rank": 1, "alias": "demo6_alias02", "minutes": 50},
    {"rank": 2, "alias": "demo6_alias03", "minutes": 50},
    {"rank": 3, "alias": "demo6_alias01", "minutes": 6}
  ]
}
```

## 3. 化名为什么不可反查

- 榜上只出现 `users.alias`，这是建班时分配的班内代号，班内唯一
  （`uk_users_class_alias`），本身不含姓名、学号、用户名；
- 接口不返回 `student_id`，也没有"按 id 查详情"的第二个接口；
- 榜行不可点击，页面不存任何 id 到前端的映射；
- `limit` 只允许 1–20，超出直接 422；其它参数（`include_details`、`student_id`、
  `sort`）被忽略，返回内容与不传时一致。

## 4. 班主任做不到的事

| 尝试 | 结果 |
|---|---|
| 看别的班汇总 / 匿名榜 | 403 |
| 调学生统计、周报、科目占比、勋章、提醒、任务接口 | 403 |
| 开始专注、完成专注、写时长 | 403，且数据库记录数不变（用例实测） |
| 通过改参数把匿名榜展开成明细 | 参数被忽略，或 limit 越界 422 |

权限全部落在接口层（`require_role` 与 `_require_class_access`），不是前端藏按钮。

## 5. 测试

```powershell
$env:DEMO_PASSWORD = "<demo 密码>"
.\.venv\Scripts\python.exe -m unittest tests.test_teacher_console -v
```

9 条接口用例：角色过滤、匿名榜字段集、参数无法展开、4 人班静默、跨班 403、
学生 403、班主任被 8 个学生接口全拒、班主任写时长被拒且记录数不变、管理员可看但同样拿不到明细。

页面自动化：

```powershell
cd frontend
$env:E2E_PASSWORD = "<demo 密码>"
$env:E2E_CHANNEL = "msedge"   # 没有 Playwright 自带 Chromium 时的回退
npm run e2e:teacher
```

9 项检查：进入看板、角色与班级、四张卡、科目构成带占比、匿名榜 3 行且无用户名、
无可点击明细入口、切换上周刷新、4 人班整页静默、控制台无 error。
截图输出 `frontend/e2e/artifacts/teacher-class6.png`、`teacher-class4.png`（已 gitignore）。

## 班级学生名单（第 4 周补充）

班主任端在看板底部展示所带班级的学生名单，与匿名榜单互相独立：

- 接口：`GET /api/classes/{class_id}/students`
- 权限：班主任（本班）/ 管理员；跨班 403、学生 403
- 字段：`username`、`alias`（学生端显示名）、`active`（在读 / 停用）
- 隐私：响应里 `privacy.contains_study_data = false`，不含分钟数、记录数、自评或趋势；
  名单与匿名榜之间没有可拼接的字段，无法借名单反查榜单上的编号
- 4 人班：名单照常显示（小班保护限制的是个人分钟数展示，不是名单本身），
  匿名榜仍按 < 5 人静默
- 测试：`tests/test_teacher_console.py::test_10_class_roster_has_no_study_data`；
  `e2e/teacher-pages.mjs` 断言名单 6 行且不含「分钟」

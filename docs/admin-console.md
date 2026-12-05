# 管理员端（T3.4）

计划表 T3.4 只要求两件事：**科目维护、勋章规则维护**，并且**不提供「代学生补记时长」的
任何入口与接口**。本文件说明这两条各自的落地方式与验证。

## 1. 页面

`AdminWorkspace.vue` 只有一个「基础配置」页，两块内容：

| 区块 | 能做什么 |
|---|---|
| 科目维护 | 新增科目、改名、启用/停用；**不提供删除** |
| 勋章规则 | 改名、改连续天数（1–365）、启用/停用 |

页面顶部有一条常驻说明：「系统不提供『代学生补记时长』」，并写明时长只能由学生本人
完成专注产生。页面上没有任何分钟 / 补记类输入框，也没有「补记」「代录」按钮——
`frontend/e2e/admin-pages.mjs` 会断言这两点。

## 2. 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/admin/subjects` | 科目列表 |
| POST | `/api/admin/subjects` | 新增（重名 409、空名 422） |
| PATCH | `/api/admin/subjects/{id}` | 改名 / 启停 |
| GET | `/api/admin/badge-rules` | 勋章规则列表 |
| POST | `/api/admin/badge-rules` | 新增规则（编码重复 409） |
| PATCH | `/api/admin/badge-rules/{id}` | 改名 / 改连续天数 / 启停 |

全部要求 `admin` 角色，班主任与学生调用一律 403。

## 3. 为什么没有「补记时长」

1. `/api/admin` 下**没有**任何接收 `student_id + minutes` 的端点。用例会把 OpenAPI 里
   所有 `/api/admin` 路径拉出来，断言路径名不含 `study` / `record` / `minute` / `focus` / `time`；
   再实际请求 `/api/admin/study-records` 这类地址，必须 404/405。
2. 管理员想写时长只能去调学生接口（`/api/focus/start`、`/api/focus/{id}/complete`），
   而那是 `require_role("student")`，返回 403。
3. 用例在调用前后各数一次 `study_records` 行数，断言"被拒的请求一行都没多写"。

这是需求文档红线「管理员不得补记时长」在代码层的落法：不是靠页面不画按钮，
而是根本没有这条路。

## 4. 启停而不是删除

- 科目被 `tasks.subject_id` 与 `study_records.subject_id` 外键引用；
- 勋章规则被已颁发的 `user_badges.badge_rule_id` 引用。

物理删除会让历史任务与历史勋章失去解释，所以统一用 `enabled = FALSE`：
学生端下单选科目时看不到停用科目，勋章判定遇到停用规则会返回 409「勋章规则未启用」，
而已颁发的勋章不受影响。

## 5. 测试

```powershell
$env:DEMO_PASSWORD = "<demo 密码>"
.\.venv\Scripts\python.exe -m unittest tests.test_admin_console -v
```

6 条接口用例：

| 用例 | 验证点 |
|---|---|
| test_01 | 班主任 / 学生访问管理端三类接口全部 403 |
| test_02 | 科目新增 201、重名 409、空名 422、改名、停用、不存在 404 |
| test_03 | 勋章规则改天数、0 天 422、不存在 404 |
| test_04 | 停用规则后学生端判定 409「勋章规则未启用」，恢复后正常 |
| test_05 | OpenAPI 里 `/api/admin` 无写时长路径；三个伪造路径 404/405 |
| test_06 | 管理员调 `/api/focus/start`、`/api/focus/1/complete` 均 403，且记录数不变 |

页面自动化：

```powershell
cd frontend
$env:E2E_PASSWORD = "<demo 密码>"
$env:E2E_CHANNEL = "msedge"   # 没有 Playwright 自带 Chromium 时的回退
npm run e2e:admin
```

7 项检查：进入管理端、角色与标题、科目 3 行带状态、勋章规则带天数输入、常驻声明、
无补记入口、控制台无 error。截图 `frontend/e2e/artifacts/admin-console.png`（已 gitignore）。

用例自己造科目并清理（按 `[TEST]` 前缀删），可重复执行。

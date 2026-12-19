# 小班保护与班级汇总（T3.2）

需求文档三.5：**4 人班不展示任何个人分钟；≥5 人仅给汇总、不能展开。**
本文件说明这条边界在代码里怎么落地、为什么这样落地、以及怎么验证。

## 1. 边界规则

| 班级内有效学生数 | 接口行为 |
|---|---|
| < 5 | 只回 `suppressed: true` + `"人数不足，暂不展示"`，`totals` 为 `null`、`subjects` 为空数组；**整个响应里没有任何分钟数字** |
| ≥ 5 | 只回班级汇总：人数、总分钟、会话数、人均、科目构成；**没有个人明细字段** |

「有效学生数」= `users` 里 `role='student' AND is_active=TRUE AND class_id=<班>` 的实时计数，
接口在每次请求时现算，并原样放进 `privacy.student_count` 返回。前端拿这个数做展示判断，
判定与展示同源，不存在"页面按 6 人算、接口按 7 人算"。

阈值常量在 `backend/app/class_analytics.py` 的 `PRIVACY_THRESHOLD = 5`。

## 2. 为什么"改参数也拿不到明细"

接口 `/api/classes/{class_id}/summary` 只接受一个有意义的口径参数 `week=current|previous`，
**代码里根本不存在"展开明细"的分支**：查询是 `GROUP BY 科目` 的聚合 SQL，
从不 `SELECT` 某个学生的分钟数。所以：

- 传 `?include_details=true`、`?expand=1`、`?student_id=1`、`?limit=100`，
  FastAPI 不认识这些参数，直接忽略，返回结果与不带参数**逐字节相同**；
- 没有第二个"详情接口"可以绕，越权矩阵里也没有可绕的入口。

这一点有测试兜底：`test_04_query_parameters_cannot_expand` 直接比对两次响应是否完全相等。

## 3. 接口契约

`GET /api/classes/{class_id}/summary?week=current`

≥ 5 人（示例取 6 人班本周真实数据）：

```json
{
  "scope": "class",
  "class_id": 1,
  "class_name": "DEMO-Class-6",
  "week": {"kind": "current", "start_date": "2026-11-30",
           "end_date": "2026-12-06", "timezone": "UTC+08:00"},
  "privacy": {"threshold": 5, "student_count": 6,
              "detail_available": false,
              "reason": "接口只提供班级汇总，不提供任何个人分钟明细"},
  "suppressed": false,
  "message": null,
  "totals": {"minutes": 104, "sessions": 11, "active_students": 3,
             "avg_minutes_per_student": 17.3},
  "subjects": [
    {"subject_id": 1, "subject_name": "数学", "minutes": 54, "ratio": 51.92},
    {"subject_id": 3, "subject_name": "计算机", "minutes": 50, "ratio": 48.08}
  ]
}
```

< 5 人（4 人班）：

```json
{
  "scope": "class",
  "class_id": 2,
  "class_name": "DEMO-Class-4",
  "week": {"kind": "current", "start_date": "2026-11-30",
           "end_date": "2026-12-06", "timezone": "UTC+08:00"},
  "privacy": {"threshold": 5, "student_count": 4,
              "detail_available": false,
              "reason": "接口只提供班级汇总，不提供任何个人分钟明细"},
  "suppressed": true,
  "message": "人数不足，暂不展示",
  "totals": null,
  "subjects": []
}
```

口径说明：

- `avg_minutes_per_student` 的分母是**班级有效学生数**（`student_count`），不是"有记录的人数"，
  这样"人均"不会因为有同学这周没学习而被抬高；
- `active_students` 单独给出，表示本周实际有记录的人数，用于解释总分钟；
- 周窗口与统计页一致：UTC+8 周一 00:00 起算，`week=previous` 取上一完整周。

## 4. 权限

| 角色 | 行为 |
|---|---|
| 班主任 | 只能看 `classes.teacher_id = 自己` 的班，跨班 403 |
| 管理员 | 可看全部班级 |
| 学生 | 一律 403 |

权限在接口层校验（`_require_class_access`），不是前端隐藏入口。

## 5. 测试

```powershell
$env:DEMO_PASSWORD = "<demo 密码>"
.\.venv\Scripts\python.exe -m unittest tests.test_class_summary -v
```

10 条用例：

| 用例 | 验证点 |
|---|---|
| test_01 | 6 人班拿到汇总，`totals` 字段集固定为四个 |
| test_02 | 汇总里没有 student_id / username / alias / details / leaderboard 等个人字段 |
| test_03 | 4 人班 `suppressed`，`totals=null`，整个响应没有 `minutes` 键 |
| test_04 | 带 include_details / expand / student_id / limit 时响应与不带参数完全相等 |
| test_05 | 4 人班带展开参数、换周仍然静默 |
| test_06 | 班主任跨班 403 |
| test_07 | 学生 403 |
| test_08 | 管理员可看两个班 |
| test_09 | 6 人 → 停用 1 人变 5 人仍给汇总 → 再停 1 人变 4 人立即静默（跑完恢复） |
| test_10 | 不存在的班级 404 |

`test_09` 是这条需求最要紧的一条：它证明边界是**按有效学生数实时判定**的，
不是写死"4 人班"/"6 人班"两个 id。

## 6. 匿名榜的编号化名（第 4 周改进）

第 3 周的匿名榜直接把 `users.alias`（如 `demo6_alias01`）显示在榜上。这个化名与学生
登录后左下角显示的标识一致，班主任只要认得这个字符串，就能把榜单条目对应到具体学生，
不满足需求「匿名时长榜」的本意。

第 4 周改为**服务端按学生 id 哈希生成的编号**，格式 `学生#四位数字`（如 `学生#1064`）：

- 同一学生在榜上始终是同一个编号，本周/上周对比不会错位；
- 编号由 `ANONYMIZE_SALT` 与 `student_id` 做 SHA-256 后取模 10000 得到，盐值不随响应返回，
  无法从编号反推 `users.alias` 或 `username`；
- 班内极低概率撞号时换一个 attempt 重算，保证编号唯一；
- 接口字段仍是 `alias`，前端不用改，但值不再是 `users.alias`。

代码位置：`backend/app/class_analytics.py` 的 `anonymized_names()`。

测试：

- `tests/test_teacher_console.py::test_02` 断言格式 `^学生#\d{4}$`、多次请求编号稳定、
  班内唯一，且编号不等于数据库里任何 `users.alias`；
- `frontend/e2e/teacher-pages.mjs` 断言页面出现「学生#四位数字」、不出现 `demo6_alias`。

实测（6 人班本周，2026-12-08）：

```
rank=1  学生#1928  50 分钟
rank=2  学生#0415  20 分钟
```


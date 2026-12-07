# 下周预估与统计范围（T4.1）

对应用户需求四.1 / 四.2：

- 四.1 下周分钟 = **最近 4 个完整周的平均值**，四舍五入取整；页面列出 4 周各自的分钟、预估值与较上周的差值；4 周为 100、120、80、100 时预估值为 100。
- 四.2 参与平均的必须是**已结束的 4 个完整周**，本周未结束的分钟不计入。

## 口径

| 项 | 定义 |
|---|---|
| 周窗口 | Asia/Shanghai 周一 00:00 起算，左闭右开 `[周一, 下周一)`；与第 2、3 周一致 |
| 完整周 | 当前周之前的 4 个完整周，由远到近排列 |
| 平均值 | 4 周分钟之和 ÷ 4 |
| 取整 | **四舍五入**，不是银行家舍入 |
| 较上周差值 | 预估值 − 最近一个完整周的分钟 |
| 本周 | 进行中，永远不参与计算；接口额外返回 `current_week.included = false` 作为证据 |

### 为什么不用内置 `round`

Python 的 `round()` 是银行家舍入：`round(100.5) == 100`、`round(101.5) == 102`，与需求里的「四舍五入」不一致。
实现里用 `math.floor(value + 0.5)`（`_round_half_up`），并有一条单测把这个差异钉住。

## 接口

`GET /api/analytics/forecast`

- 仅学生角色；班主任、管理员调用返回 403。
- 查询只带当前登录学生的 `student_id`，同班他人记录不可能进入结果。
- 失败（数据库异常）返回 503 `{"detail": "预估暂不可用"}`，不返回任何替代数字。

示例（`demo6_s01`，2026-12-07 周一实测）：

```json
{
  "timezone": "UTC+08:00",
  "weeks": [
    {"start_date": "2026-11-09", "end_date": "2026-11-15", "minutes": 100, "sessions": 2},
    {"start_date": "2026-11-16", "end_date": "2026-11-22", "minutes": 120, "sessions": 2},
    {"start_date": "2026-11-23", "end_date": "2026-11-29", "minutes": 80,  "sessions": 2},
    {"start_date": "2026-11-30", "end_date": "2026-12-06", "minutes": 100, "sessions": 2}
  ],
  "average_minutes": 100.0,
  "forecast_minutes": 100,
  "diff_vs_last_week": 0,
  "current_week": {"start_date": "2026-12-07", "end_date": "2026-12-13",
                   "minutes": 2, "sessions": 2, "included": false},
  "scope": "self"
}
```

## 与实施计划表格的一处出入

《四周实施计划》T4.1 写的是「100 / 120 / 80 / 100 → 预估 100，较上周差值 +20（100 − 80）」。
但种子数据的时间顺序是 **11-09 = 100、11-16 = 120、11-23 = 80、11-30 = 100**，
最近一个完整周（11-30）是 **100**，因此按「预估 − 最近完整周」算出来是 **0**，不是 +20。
计划里的 +20 对应的是 100 − 80，把 11-23 那周当成了「上周」。

按需求文档四.1 的措辞「较上周的差值」，这里实现为**与最近一个完整周比较**，实测 `demo6_s01` 为 0。
单测里另用 100/120/80/140 验证了负差值（110 − 140 = −30）、用 100/120/81/101 验证了 .5 向上取整（→ 101）。
若演示时一定要展示 +20，可把演示数据改成 100/120/80/90（预估 98、差值 +8）一类组合，不必改代码。

## 代码位置

| 层 | 文件 | 内容 |
|---|---|---|
| 纯函数 | `backend/app/analytics_metrics.py` | `_round_half_up`、`complete_week_windows`、`build_forecast` |
| 接口 | `backend/app/analytics.py` | `GET /api/analytics/forecast` |
| 页面 | `frontend/src/components/StudentWeeklyReport.vue` | 「下周学习分钟预估」区块：预估、较上周差值、4 个完整周卡片、本周不计入声明 |

## 测试

- `tests/test_forecast.py`：**13 条**。覆盖种子 100/120/80/100 → 100、本周 300 分钟不影响、.5 向上取整、空记录、跨年周窗口、周一 00:00 边界、更早记录被忽略、负差值、`weeks` 参数、非法参数。
- `frontend/e2e/student-pages.mjs`：新增 1 项「下周预估 = 4 周平均四舍五入」，学生端页面检查从 11 项变为 **12 项**；用 `demo6_s01` 实测 `[100,120,80,100] → 100`。

```powershell
# 纯函数单测
.\.venv\Scripts\python.exe -m unittest tests.test_forecast -v

# 页面检查（需 API、替身、前端已启动）
cd frontend
$env:E2E_PASSWORD="<演示密码>"; $env:E2E_CHANNEL="msedge"; $env:E2E_USER="demo6_s01"
npm run e2e:student
```

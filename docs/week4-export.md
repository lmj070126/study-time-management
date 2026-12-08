# 个人周报导出（T4.2）

对应用户需求四.3 / 四.4：

- 四.3 下载的周报**仅含本人数据**，不得出现同班他人的分钟；人数不足 5 人的班级，学生仍可下载本人周报。
- 四.4 导出内容含 **4 周分钟、预估值（演示数据 100）与较上周差值**，并与页面一致。

提供 **CSV** 与 **Excel（xlsx）** 两种下载格式：CSV 兼容性最好，xlsx 带列宽与表头样式，
Excel 打开时前三列不会挤在一起。

## 接口

`GET /api/analytics/weekly-report/export?format=csv|xlsx`

| 项 | 值 |
|---|---|
| 角色 | 仅学生；班主任、管理员返回 403 |
| 数据范围 | `student_id = 当前登录用户`，查询 `[本周一 − 28 天, 下周一)` 的本人记录 |
| `format=csv`（默认） | `text/csv; charset=utf-8`，带 UTF-8 BOM |
| `format=xlsx` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
| 文件名 | `attachment; filename="study-weekly-report-<用户名>-<日期>.csv|.xlsx"` |
| 失败 | 数据库异常返回 503 `{"detail": "导出暂不可用"}` |

> 校验：`format` 只接受 `csv` / `xlsx`，其他值返回 422。

## 内容结构

### CSV

```
学生学习时间周报（仅本人数据）
学生账号,demo6_s01
导出日期,<当天>
时区,Asia/Shanghai（UTC+08:00）
周口径,周一 00:00 起算；本周进行中，不计入下周预估

一、本周与上周
区间,起始日期,结束日期,分钟数,专注次数
本周（进行中）,…,6,6
上周（完整）,…,100,2
差值（本周 − 上周）,,,-94,

二、最近 4 个完整周
序号,起始日期,结束日期,分钟数,专注次数
1,…,100,2
2,…,120,2
3,…,80,2
4,…,100,2
4 周合计,,,400,
4 周平均,,,100.0,

三、下周预估
预估值（4 周平均四舍五入）,100
最近完整周（上周）分钟,100
较上周差值（预估值 − 上周）,0
本周进行中分钟（不计入预估）,6

备注,本文件只含当前登录学生本人数据，不含同班其他同学的分钟数。
```

### Excel（xlsx）

同一个工作表「学习周报」，内容与 CSV 一致，另外做了排版：

| 项 | 设置 |
|---|---|
| 列宽 | A 30 / B 14 / C 14 / D 12 / E 12，前三列不再挤压 |
| 标题 | 首行合并 A1:E1，加粗 15 号深蓝 |
| 节标题 | 「一、本周与上周」等合并整行，蓝底白字 |
| 表头 | 浅蓝底、加粗、居中、细边框 |
| 数值列 | 分钟数 / 专注次数居中 |
| 说明行 | 「备注」整行合并，注明仅本人数据 |

实现位置：`backend/app/analytics.py` 的 `_render_weekly_xlsx()`（openpyxl）。

## 与页面的一致性

页面与导出由**同一份纯函数**计算，避免两处算法漂移：

| 数据 | 页面 | 导出 |
|---|---|---|
| 本周 / 上周 / 差值 | `GET /api/analytics/weekly-report` → `build_weekly_report` | 同函数 |
| 4 周分钟 / 预估 / 较上周 | `GET /api/analytics/forecast` → `build_forecast` | 同函数 |

导出接口内部同时调用这两个函数，不做第二次取数，因此页面看到的数字与文件逐项相同。

## 前端

`frontend/src/components/StudentWeeklyReport.vue` 页头有 **「导出 Excel」** 按钮：

- 用 `axios` 以 `responseType: 'blob'` 请求 `?format=xlsx`，带 `Authorization` 头；
- 文件名从 `Content-Disposition` 解析，下载后页头短暂显示「已导出 HH:MM:SS」；
- 401 时回到登录态，其余失败显示「导出失败，请稍后重试。」

## 测试

`tests/test_weekly_export.py`：**12 条**。

CSV 格式（7 条）：

1. 学生拿到 `text/csv` + `attachment` + `.csv` 文件名；
2. 导出含 4 个完整周；
3. 导出预估值 = 4 周平均值四舍五入（自洽校验，不硬编码）；
4. 导出声明本周不计入；
5. 导出含「仅本人数据」范围说明；
6. 教师 403；
7. 4 人班学生仍可下载本人周报。

Excel 格式（5 条）：

1. 学生拿到 xlsx 附件（content-type / 文件名 / 大小）；
2. 工作表名「学习周报」、标题正确、**A/B/C 三列都设了列宽**（A≥20、B/C≥12）；
3. 含 4 个完整周且预估值 = 4 周平均四舍五入；
4. 教师 403；
5. 4 人班学生可下载。

`frontend/e2e/student-pages.mjs`：页面自动化里「导出 Excel 6180 字节」一项，
校验下载文件名 `.xlsx`、文件非空且以 ZIP 头 `PK` 开始；学生端检查共 **13 项**。

```powershell
set DEMO_PASSWORD=<演示密码>
.\.venv\Scripts\python.exe -m unittest tests.test_weekly_export -v

cd frontend
$env:E2E_PASSWORD="<演示密码>"; $env:E2E_CHANNEL="msedge"; $env:E2E_USER="demo6_s01"
npm run e2e:student
```

## 注意

跑测试或页面自动化会往数据库写记录，**演示前请重跑 `scripts/seed_demo.py`** 复位演示数据，
否则本周分钟与差值会和验收表对不上（第 3 周交接文档「数据库测试残留」一条同样适用于此）。

`openpyxl`（3.1.5）与 `et-xmlfile`（2.0.0）已加入 `backend/requirements.txt`。

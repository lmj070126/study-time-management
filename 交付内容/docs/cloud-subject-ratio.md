# 云函数① 科目时长占比 —— 接口契约与降级验收

对应任务：第 2 周 T2.2（3.0 人·日）

## 1. 接口契约

### 调用方 → 云函数

HTTP POST，请求体 JSON：

| 字段 | 类型 | 说明 |
|---|---|---|
| `student_id` | int | 学生用户 id，仅用于云端日志与回显 |
| `records` | array | 本周已完成的明细，元素为 `{subject_id, subject_name, minutes}` |

### 云函数 → 调用方

```json
{
  "state": "ok",
  "student_id": 12,
  "total_minutes": 51,
  "subjects": [
    {"subject_id": 2, "subject_name": "英语", "minutes": 50, "ratio": 98.04},
    {"subject_id": 1, "subject_name": "数学", "minutes": 1, "ratio": 1.96}
  ]
}
```

口径约束：

- 分母是**全部科目分钟之和**，不是单科最大值，也不是记录条数；
- 无有效记录时 `total_minutes = 0`、`subjects = []`，绝不返回 `NaN`；
- `minutes <= 0` 的明细直接丢弃，不做猜测式修正；
- 占比保留两位小数，按分钟降序、科目名升序排列；
- 返回体缺少 `state: ok` 或 `subjects` 即视为契约不符，按不可用处理。

字段名用 `state` 而不是 `status`：FunctionGraph 同步调用时函数输出即响应体，
华为云 SDK 的 `InvokeFunctionResponse.status` 是 int 型调用状态码，
重名会让 SDK 反序列化抛 `ValueError`。

### 鉴权与超时

- 鉴权：线上走 FunctionGraph 的调用鉴权（IAM AK/SK），密钥只从环境变量读取，不入库、不入仓；
- 超时：`CLOUD_TIMEOUT_SECONDS`，默认 **3 秒**；
- 地址：`CLOUD_FUNCTION_URL`，本地开发指向替身 `http://127.0.0.1:9101/`。

## 2. 后端接口

`GET /api/analytics/subject-ratio`（仅学生角色）

成功返回 `source: "cloud"`，页面据此区分数据来源。云端不可用时返回：

```json
{"detail": "统计暂不可用"}
```

HTTP 503，**响应体中不含任何分钟数字**。

## 3. 降级验收（本地实测）

环境：MySQL 8.0.44 + FastAPI + 本地替身 `cloud/subject_ratio/local_stub.py`

| 场景 | 替身模式 | 实测结果 |
|---|---|---|
| 正常 | `ok` | HTTP 200，45 ms，`英语 50 分钟 98.04%`、`数学 1 分钟 1.96%`，与库内数据一致 |
| 云函数超时 | `slow`（延迟 6 s） | HTTP 503，**3060 ms** 触发超时，返回"统计暂不可用" |
| 云函数报错 | `error`（500） | HTTP 503，19 ms，返回"统计暂不可用" |
| 响应不可解析 | `badjson` | HTTP 503，21 ms，返回"统计暂不可用" |

三条失败分支均**未回落到本地计算结果**：503 响应体只有一句提示，没有科目分钟或占比数字。

## 4. 云端本地一致性

路由内同时按同一规则本地算一份，仅用于比对：

- 一致：正常返回云端结果，不额外记录；
- 不一致：`logger.error` 记录 `科目占比云端与本地不一致 student=... cloud=... local=...`，用于报警；
- 无论是否一致，**展示结果始终取云端**。

单测覆盖：`tests/test_subject_ratio_metrics.py`，9 项通过（含 25+25=50 记 100%、数学 60/英语 40 记 60%/40%、空周不产生 NaN、云端本地一致性、差异报警）。

## 5. 尚未完成

- 真实 FunctionGraph 部署：需要华为云账号 AK/SK，本地替身只验证了契约与降级，未验证真实云端时延；
- 免费额度截图仍未取证（T1.6 遗留）；
- 前端页面尚未切换：`StudentAnalytics.vue` 目前仍调用 `/api/analytics/overview` 使用本地聚合，接入云端占比属于 T2.5 页面雏形的工作。

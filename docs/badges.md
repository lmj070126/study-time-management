# 勋章判定与颁发（T2.3）

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/badges/evaluate` | 判定当前学生是否应获"连续 7 天"勋章，达标则颁发 |
| GET | `/api/badges` | 已获勋章列表 + 当前连续进度 |

均仅学生角色可访问，教师调用返回 403。

### POST /api/badges/evaluate

```json
{
  "awarded": true,
  "badge_code": "streak_7d",
  "badge_name": "连续7天学习",
  "streak_days": 8,
  "required_days": 7,
  "streak_start_date": "2026-11-25",
  "today": "2026-12-02"
}
```

### GET /api/badges

```json
{
  "badges": [
    {"badge_code": "streak_7d", "badge_name": "连续7天学习",
     "streak_start_date": "2026-11-25", "streak_end_date": "2026-12-02",
     "awarded_at": "2026-12-02T06:27:40.020087"}
  ],
  "progress": {"badge_code": "streak_7d", "streak_days": 8,
               "required_days": 7, "streak_start_date": "2026-11-25"}
}
```

## 判定规则

1. 取该学生全部有学习记录的 UTC+8 本地日期；
2. 从**今天**往回数连续天数；今天还没有记录时，今天这个自然日尚未结束，不算断签，从昨天往回数
   （第 3 周 T3.1 修复；昨天与今天都没有记录才算断签，返回 0）；
3. 连续天数 ≥ 规则要求（默认 7 天，管理员可改 1–365）且该 `streak_start_date` 未颁过，才写 `user_badges`；
4. 写入用 `ON DUPLICATE KEY UPDATE id = id`，依赖唯一键
   `(student_id, badge_rule_id, streak_start_date)` 吸收并发冲突。

## 实测结果（2026-12-02）

账号 `demo6_s03`，本地记录日 `11-25 ~ 12-01`：

| 步骤 | 结果 |
|---|---|
| 今日尚无记录时判定 | `awarded=false`，`streak_days=0`（证明从今天往回数） |
| 补一条今日记录后判定 | `awarded=true`，`streak_days=8`，`streak_start_date=2026-11-25` |
| 立即再判定第二次 | `awarded=false`，同一连续期不重复颁发 |
| 第三次判定 | `awarded=false` |
| **两个请求并发判定** | 一个 `awarded=true`，一个 `awarded=false`，库中该键仅 1 行 |

测试文件：`tests/test_badge_api.py`（4 项通过，含教师 403 边界），
规则单测：`tests/test_badge_reminder_rules.py`。

> 注：上表是 2026-12-02 的实测快照。第 3 周 T3.1 修复了日期边界：今天尚无记录时不再判 0，
> 而是从昨天往回数（今天这个自然日还没结束）；昨天与今天都没有记录才算断签。
> 同时去掉了云端「最多回溯 7 天」的窗口，连续超过 7 天时起点不再每天后移、不会重复颁发，
> 管理员把门槛改到 7 天以上也能正确判定。详见 `docs/week3-fixes.md`。

## 未做

- 定时触发与整点调度：第 3 周 T3.1；
- 前端展示：第 2 周 T2.5。

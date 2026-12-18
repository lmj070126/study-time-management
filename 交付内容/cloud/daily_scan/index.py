# -*- coding: utf-8 -*-
"""函数② T3.1：每日定时触发的连续 7 日扫描。

设计要点（与课程验收条款一一对应）
--------------------------------
1. 手工触发与定时触发共用同一入口：`handler(event, context)` 只认事件内容，
   由 `trigger_type == "TIMER"` 判定来源，两条路径走同一段判定代码。
2. 同一轮连续只颁一次：判定结果里给出 `should_award`，键为学生 + 连续区间起点；
   已颁过的起点通过 `awarded_start_dates` 传入，命中即 `action="skip_existing"`。
   真正的"只落一条"由数据库唯一键 (student_id, badge_rule_id, streak_start_date)
   兜底，本函数只保证判定确定、可重复。
3. 幂等可核对：`scan_id` 与 `digest` 都是 (as_of, required_days, 入参记录) 的纯函数，
   同一轮重复触发得到完全相同的 scan_id 与 digest，便于与手工触发并排对照。
4. 日志只打聚合值（扫描编号、触发源、人数、候选数、耗时），不打学生标识与明细。

入参（全部可选）::

    {
      "as_of": "2026-12-04",                  # 指定业务日，便于复现
      "time": "2026-12-04T01:00:00+08:00",    # 定时触发器投递的时间
      "trigger_type": "TIMER",                # 定时事件自带
      "required_days": 7,
      "records": [{"student_key": "s01",
                   "recorded_dates": ["2026-11-28", "..."]}],
      "awarded_start_dates": {"s01": ["2026-11-28"]}
    }
"""

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = "1.0"
FUNCTION_NAME = "study-time-daily-scan"
UTC_PLUS_8 = timezone(timedelta(hours=8))
WINDOW_DAYS = 7
DEFAULT_REQUIRED_DAYS = 7


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day"):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def resolve_as_of(event):
    """业务日：显式 as_of 优先，其次定时事件的 time 按 UTC+8 取日，最后取当前。"""
    explicit = event.get("as_of")
    if explicit:
        return _as_date(explicit)
    stamp = event.get("time")
    if stamp:
        try:
            parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC_PLUS_8)
            return parsed.astimezone(UTC_PLUS_8).date()
        except ValueError:
            pass
    return datetime.now(UTC_PLUS_8).date()


def trigger_kind(event):
    if str(event.get("trigger_type", "")).upper() == "TIMER":
        return "timer"
    if str(event.get("source", "")).lower() == "timer":
        return "timer"
    return "manual"


def current_streak(recorded_dates, as_of):
    """从 as_of 往回数的连续天数（T3.1 日期边界修复）。

    与后端 analytics_metrics.current_streak 同一口径：
    - as_of 当天已有记录：从 as_of 往回数；
    - as_of 当天还没有记录：今天还没结束不算断签，从昨天往回数
      （每日 01:00 的定时扫描落在这个分支）；
    - 昨天也没有记录：断签，返回 (0, None)。

    关键点：**不设窗口上限**。早期版本只回溯 7 天，导致
      1) 连续超过 7 天的人每天都被算成"新的一轮"（起点每天后移）→ 重复发勋章；
      2) 管理员把门槛调到 7 以上时永远达不到。
    现在回溯到真正的断签处，起点在整段连续期内保持不变。
    """
    days = {_as_date(item) for item in recorded_dates}
    if as_of in days:
        cursor = as_of
    elif (as_of - timedelta(days=1)) in days:
        cursor = as_of - timedelta(days=1)
    else:
        return 0, None
    length = 0
    start = None
    while cursor in days:
        start = cursor
        length += 1
        cursor -= timedelta(days=1)
    return length, start


def decide(records, awarded_start_dates, as_of, required_days):
    """逐个学生给出连续天数与颁发判定，顺序稳定（按 student_key 排序）。"""
    awarded = awarded_start_dates or {}
    decisions = []
    for item in sorted(records, key=lambda row: str(row.get("student_key", ""))):
        key = str(item.get("student_key", ""))
        length, start = current_streak(item.get("recorded_dates") or [], as_of)
        awarded_before = {_as_date(x) for x in awarded.get(key, [])}
        eligible = length >= required_days
        already = eligible and start in awarded_before
        decisions.append({
            "student_key": key,
            "streak_days": length,
            "streak_start_date": start.isoformat() if start else None,
            "eligible": eligible,
            "action": "skip_existing" if already else ("award" if eligible else "none"),
        })
    return decisions


def core_payload(as_of, required_days, decisions):
    """参与 digest 的主体：不含触发源与耗时，因此两种触发可直接比对。"""
    window_days = max(WINDOW_DAYS, int(required_days))
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of.isoformat(),
        "window": {
            "start_date": (as_of - timedelta(days=window_days - 1)).isoformat(),
            "end_date": as_of.isoformat(),
            "days": window_days,
            "timezone": "UTC+08:00",
        },
        "required_days": required_days,
        "decisions": decisions,
    }


def digest_of(payload):
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def notify_backend(result, event):
    """华为云 TIMER 定时触发时，把"该做一次真实扫描"通知给后端（T3.1 完整链路）。

    为什么要回调：FunctionGraph 在公网，连不到本机 MySQL，定时事件本身也不带
    学生数据。所以定时触发只负责"喊一声"，真正从库里取数、调用本函数做判定、
    再把勋章写进 user_badges 的是后端 /api/internal/badges/scan。

    触发条件严格限定为**定时器原始事件**（带 trigger_type=TIMER 且不带 records）。
    后端扫描时也会调用本函数，但会带上 records，因此不会再次回调，没有递归。

    需要的函数环境变量：
        CALLBACK_URL        后端扫描地址，例如 https://<后端>/api/internal/badges/scan
        SCHEDULE_TOKEN      与后端 .env 相同的共享令牌（写进 X-Schedule-Token）
        CALLBACK_TIMEOUT_SECONDS  可选，默认 25
    未配置时返回 noop，不影响判定结果。
    """
    if result.get("trigger") != "timer" or "records" in event:
        return {"mode": "noop", "status": "skipped",
                "reason": "只有不带 records 的定时器原始事件才回调后端"}
    url = os.getenv("CALLBACK_URL")
    if not url:
        return {"mode": "noop", "status": "skipped", "reason": "CALLBACK_URL 未配置"}

    token = os.getenv("SCHEDULE_TOKEN") or os.getenv("CALLBACK_TOKEN")
    timeout = float(os.getenv("CALLBACK_TIMEOUT_SECONDS", "25"))
    payload = {"trigger": "timer", "as_of": result["core"]["as_of"]}
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Schedule-Token"] = token
    try:
        import urllib.request

        request = urllib.request.Request(
            url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            summary = None
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    inner = data.get("summary") or {}
                    summary = {
                        "scan_id": data.get("scan_id"),
                        "inserted": inner.get("inserted"),
                        "skipped_existing": inner.get("skipped_existing"),
                    }
            except ValueError:
                summary = {"raw": raw[:200]}
            result = {"mode": "http",
                      "status": "ok" if response.status == 200 else "failed",
                      "http_status": response.status,
                      "result": summary}
            return result
    except Exception as exc:  # noqa: BLE001 - 回调失败不能让本次判定失败
        return {"mode": "http", "status": "failed", "error": type(exc).__name__}


def handler(event, context=None):  # noqa: A002 - FunctionGraph 固定签名
    started = time.time()
    event = event or {}

    as_of = resolve_as_of(event)
    trigger = trigger_kind(event)
    required_days = int(event.get("required_days") or DEFAULT_REQUIRED_DAYS)
    decisions = decide(
        event.get("records") or [],
        event.get("awarded_start_dates"),
        as_of,
        required_days,
    )

    core = core_payload(as_of, required_days, decisions)
    scan_id = "scan-%s" % core["as_of"]
    result = {
        "state": "ok",
        "function": FUNCTION_NAME,
        "trigger": trigger,
        "trigger_name": event.get("trigger_name"),
        "scan_id": scan_id,
        "core": core,
        "digest": digest_of(core),
        "summary": {
            "students": len(decisions),
            "eligible": sum(1 for item in decisions if item["eligible"]),
            "to_award": sum(1 for item in decisions if item["action"] == "award"),
            "skipped_existing": sum(
                1 for item in decisions if item["action"] == "skip_existing"),
        },
    }
    result["dispatch"] = notify_backend(result, event)
    result["elapsed_ms"] = int(round((time.time() - started) * 1000))

    print(json.dumps({
        "scan_id": scan_id,
        "trigger": trigger,
        "digest": result["digest"],
        "students": result["summary"]["students"],
        "to_award": result["summary"]["to_award"],
        "skipped_existing": result["summary"]["skipped_existing"],
        "elapsed_ms": result["elapsed_ms"],
    }, ensure_ascii=False))
    return result


if __name__ == "__main__":
    demo = {
        "trigger_type": "TIMER",
        "time": "2026-12-04T01:00:00+08:00",
        "records": [
            {"student_key": "s01", "recorded_dates": [
                "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01",
                "2026-12-02", "2026-12-03", "2026-12-04"]},
            {"student_key": "s02", "recorded_dates": [
                "2026-11-27", "2026-11-28", "2026-11-29"]},
        ],
        "awarded_start_dates": {"s01": []},
    }
    print(json.dumps(handler(demo), ensure_ascii=False, indent=2))

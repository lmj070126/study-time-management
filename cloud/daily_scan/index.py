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


def current_streak(recorded_dates, as_of, window_days=WINDOW_DAYS):
    """从 as_of 往回数的连续天数；今天（as_of）无记录即 0，断签后不补算。"""
    days = {_as_date(item) for item in recorded_dates}
    floor = as_of - timedelta(days=window_days - 1)
    length = 0
    start = None
    cursor = as_of
    while cursor >= floor and cursor in days:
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
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of.isoformat(),
        "window": {
            "start_date": (as_of - timedelta(days=WINDOW_DAYS - 1)).isoformat(),
            "end_date": as_of.isoformat(),
            "days": WINDOW_DAYS,
            "timezone": "UTC+08:00",
        },
        "required_days": required_days,
        "decisions": decisions,
    }


def digest_of(payload):
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def dispatch(payload):
    """可选：配置 CALLBACK_URL 时把扫描结果回传后端；未配置即 noop，不影响判定。"""
    url = os.getenv("CALLBACK_URL")
    if not url:
        return {"mode": "noop", "target": None, "status": "skipped"}
    try:
        import urllib.request

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            return {"mode": "http", "target": url, "status": "ok",
                    "http_status": response.status}
    except Exception as exc:  # noqa: BLE001 - 回调失败不能让扫描判定失败
        return {"mode": "http", "target": url, "status": "failed",
                "error": type(exc).__name__}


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
    result["dispatch"] = dispatch(result["core"])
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

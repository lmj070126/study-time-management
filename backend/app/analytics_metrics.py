"""Pure calculations for the student's UTC+8 study dashboard.

The source of credited study minutes is study_records, not focus_sessions.
Records are attributed to the local calendar day of their start time.
"""

import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Mapping

UTC_PLUS_8 = timezone(timedelta(hours=8))


def local_study_date(started_at: datetime) -> date:
    """Convert a database UTC DATETIME (naive or aware) to UTC+8 date."""
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    return started_at.astimezone(UTC_PLUS_8).date()


def _coerce_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def minutes_by_local_day(records: Iterable[Mapping]) -> dict[date, int]:
    """把明细按 UTC+8 本地日聚合为分钟数，空输入返回空字典。"""
    totals: dict[date, int] = defaultdict(int)
    for record in records:
        minutes = int(record["minutes"])
        if minutes <= 0:
            continue
        totals[local_study_date(record["started_at"])] += minutes
    return dict(totals)


def current_streak(
    recorded_dates: Iterable[date], today_local: date
) -> tuple[int, date | None]:
    """从今天往回数的连续学习天数。

    日期边界（T3.1 修复）：
    - 今天已有记录：从今天往回数；
    - 今天还没有记录：今天这个自然日还没结束，不算断签，从昨天往回数
      （每日 01:00 的定时扫描也落在这个分支，不会因为"新的一天刚开始"而清零）；
    - 昨天也没有记录：判定为断签，返回 (0, None)，断签后不补算历史最长连续。

    连续区间的起点是这段连续的第一天：继续学习只是把区间往后延长，起点不变，
    因此同一轮连续只会绑定一个 streak_start_date，不会被重复颁发。
    """
    dates = {_coerce_date(item) for item in recorded_dates}
    length = 0
    start: date | None = None
    if today_local in dates:
        cursor = today_local
    elif (today_local - timedelta(days=1)) in dates:
        cursor = today_local - timedelta(days=1)
    else:
        return 0, None
    while cursor in dates:
        start = cursor
        length += 1
        cursor -= timedelta(days=1)
    return length, start


def badge_decision(
    *,
    recorded_dates: Iterable[date],
    today_local: date,
    awarded_start_dates: Iterable[date] = (),
    required_days: int = 7,
) -> dict:
    """连续 7 天勋章判定。

    "should_insert" 为 True 才写一条 user_badges；同一连续区间只颁一次，
    因此延长连续天数时 streak_start_date 不变，重复触发也不会重复颁发。
    """
    length, start = current_streak(recorded_dates, today_local)
    awarded = {_coerce_date(item) for item in awarded_start_dates}
    eligible = length >= required_days
    return {
        "streak_days": length,
        "streak_start_date": start,
        "eligible": eligible,
        "should_insert": eligible and start not in awarded,
    }


def reminder_decision(
    *, minutes_today: int, already_reminded: bool, threshold: int = 180
) -> bool:
    """休息提醒判定：当日累计分钟首次达到阈值时提示一次。

    179 分钟不提示；180 分钟提示；记到 181 分钟时因为已有服务端标记，不再提示。
    标记是否存在由调用方查 daily_reminders 唯一键（学生,日期,类型）得出。
    """
    if already_reminded:
        return False
    return int(minutes_today) >= threshold


def week_window(today_local: date) -> tuple[date, date]:
    """该日所在自然周的窗口：周一 00:00 起算，返回 [周一, 下周一)。

    Asia/Shanghai 没有夏令时，这里只做日期运算，时区换算由查询边界负责。
    """
    monday = today_local - timedelta(days=today_local.weekday())
    return monday, monday + timedelta(days=7)


def _window_totals(records: Iterable[Mapping], start: date, end: date) -> dict:
    minutes = 0
    sessions = 0
    for record in records:
        day = local_study_date(record["started_at"])
        if not (start <= day < end):
            continue
        value = int(record["minutes"])
        if value <= 0:
            continue
        minutes += value
        sessions += 1
    return {"minutes": minutes, "sessions": sessions}


def build_weekly_report(
    *,
    today_local: date,
    current_records: Iterable[Mapping],
    previous_records: Iterable[Mapping],
) -> dict:
    """本周 / 上周分钟与差值（本周 − 上周），只使用已传入的本人记录。

    本周是进行中的周，数字随时会变；上周是完整周。上周为 0 时差值比例返回 None，
    避免除零，也避免把「从无到有」说成无穷增长。
    """
    current_start, current_end = week_window(today_local)
    previous_start = current_start - timedelta(days=7)
    previous_end = current_start

    current = _window_totals(current_records, current_start, current_end)
    previous = _window_totals(previous_records, previous_start, previous_end)
    diff = current["minutes"] - previous["minutes"]

    return {
        "timezone": "UTC+08:00",
        "current_week": {
            "start_date": current_start.isoformat(),
            "end_date": (current_end - timedelta(days=1)).isoformat(),
            **current,
        },
        "previous_week": {
            "start_date": previous_start.isoformat(),
            "end_date": (previous_end - timedelta(days=1)).isoformat(),
            **previous,
        },
        "diff_minutes": diff,
        "diff_ratio": (
            round(diff * 100 / previous["minutes"], 1) if previous["minutes"] else None
        ),
        "trend": "up" if diff > 0 else "down" if diff < 0 else "flat",
    }


def _round_half_up(value: float) -> int:
    """四舍五入取整。

    内置 round() 是银行家舍入（100.5 → 100、101.5 → 102），与需求的
    「四舍五入」不一致，因此这里显式做 half-up。
    """
    return int(math.floor(value + 0.5))


def complete_week_windows(
    today_local: date, weeks: int = 4
) -> list[tuple[date, date]]:
    """最近 N 个已结束完整周的窗口，由远到近排列。

    本周是进行中的周，一律不计入；N=4 时返回「上上周、上周、前两周、前三周」
    的逆序即为第三个参数，实际含义是 relative -4 到 relative -1。
    """
    if weeks <= 0:
        raise ValueError("weeks must be positive")
    current_start, _ = week_window(today_local)
    return [
        (
            current_start - timedelta(days=7 * offset),
            current_start - timedelta(days=7 * (offset - 1)),
        )
        for offset in range(weeks, 0, -1)
    ]


def build_forecast(
    *,
    today_local: date,
    records: Iterable[Mapping],
    weeks: int = 4,
) -> dict:
    """下周预估 = 最近 N 个已结束完整周的平均分钟，四舍五入取整（T4.1）。

    只取完整周：即使调用方把本周（进行中）的记录一起传进来，窗口也不覆盖本周，
    因此本周分钟对预估值没有影响。较上周差值 = 预估 − 最近一个完整周的分钟。
    """
    current_start, current_end = week_window(today_local)
    week_items = []
    for start, end in complete_week_windows(today_local, weeks):
        totals = _window_totals(records, start, end)
        week_items.append(
            {
                "start_date": start.isoformat(),
                "end_date": (end - timedelta(days=1)).isoformat(),
                "minutes": totals["minutes"],
                "sessions": totals["sessions"],
            }
        )

    average = sum(item["minutes"] for item in week_items) / len(week_items)
    forecast_minutes = _round_half_up(average)
    last_week_minutes = week_items[-1]["minutes"]
    current_totals = _window_totals(records, current_start, current_end)

    return {
        "timezone": "UTC+08:00",
        "weeks": week_items,
        "average_minutes": round(average, 2),
        "forecast_minutes": forecast_minutes,
        "diff_vs_last_week": forecast_minutes - last_week_minutes,
        "current_week": {
            "start_date": current_start.isoformat(),
            "end_date": (current_end - timedelta(days=1)).isoformat(),
            "minutes": current_totals["minutes"],
            "sessions": current_totals["sessions"],
            "included": False,
        },
    }


def subject_totals(records: Iterable[Mapping]) -> list[dict]:
    """按科目汇总分钟与占比，口径与云函数一致（分母为全部科目分钟之和）。

    无有效记录时返回空列表；占比为 0 时返回 0.0，不产生 NaN。
    """
    buckets: dict[int, dict] = {}
    total = 0
    for record in records:
        minutes = int(record["minutes"])
        if minutes <= 0:
            continue
        subject_id = int(record["subject_id"])
        bucket = buckets.setdefault(
            subject_id,
            {
                "subject_id": subject_id,
                "subject_name": str(record["subject_name"]),
                "minutes": 0,
            },
        )
        bucket["minutes"] += minutes
        total += minutes

    result = []
    for bucket in buckets.values():
        bucket["ratio"] = round(bucket["minutes"] * 100 / total, 2) if total else 0.0
        result.append(bucket)
    result.sort(key=lambda item: (-item["minutes"], item["subject_name"]))
    return result


def build_overview(
    *,
    today_local: date,
    weekly_records: Iterable[Mapping],
    history_days: Iterable[date],
    task_total: int,
    task_done: int,
) -> dict:
    """Build a complete 7-local-calendar-day student statistics response.

    Weekly records must already be filtered by authenticated student and UTC
    time bounds. Efficiency is the unweighted mean of session self-ratings.
    """
    start_date = today_local - timedelta(days=6)
    days = [start_date + timedelta(days=offset) for offset in range(7)]
    daily_map = {
        day: {"date": day.isoformat(), "minutes": 0,
              "sessions": 0, "average_rating": None}
        for day in days
    }
    rating_sums = defaultdict(int)
    subject_map = {}
    total_rating = 0
    session_count = 0

    for record in weekly_records:
        started_day = local_study_date(record["started_at"])
        if started_day not in daily_map:
            continue
        minutes = int(record["minutes"])
        rating = int(record["rating"])
        if minutes <= 0 or not 1 <= rating <= 5:
            raise ValueError("Invalid recorded study minutes or self-rating")

        current_day = daily_map[started_day]
        current_day["minutes"] += minutes
        current_day["sessions"] += 1
        rating_sums[started_day] += rating
        total_rating += rating
        session_count += 1

        sid = int(record["subject_id"])
        if sid not in subject_map:
            subject_map[sid] = {
                "subject_id": sid,
                "subject_name": str(record["subject_name"]),
                "minutes": 0,
                "sessions": 0,
            }
        subject_map[sid]["minutes"] += minutes
        subject_map[sid]["sessions"] += 1

    for day in days:
        item = daily_map[day]
        if item["sessions"]:
            item["average_rating"] = round(
                rating_sums[day] / item["sessions"], 2
            )

    recorded_dates = {_coerce_date(day) for day in history_days}
    cursor = today_local if today_local in recorded_dates else today_local - timedelta(days=1)
    streak_days = 0
    while cursor in recorded_dates:
        streak_days += 1
        cursor -= timedelta(days=1)

    task_total = int(task_total)
    task_done = int(task_done)
    if task_total < 0 or not 0 <= task_done <= task_total:
        raise ValueError("Invalid task counts")

    return {
        "period": {
            "timezone": "UTC+08:00",
            "start_date": start_date.isoformat(),
            "end_date": today_local.isoformat(),
        },
        "summary": {
            "today_minutes": daily_map[today_local]["minutes"],
            "week_minutes": sum(item["minutes"] for item in daily_map.values()),
            "week_sessions": session_count,
            "week_avg_rating": (
                round(total_rating / session_count, 2) if session_count else None
            ),
            "streak_days": streak_days,
            "task_total": task_total,
            "task_done": task_done,
            "task_completion_rate": (
                round(task_done * 100 / task_total, 1) if task_total else 0.0
            ),
        },
        "daily": [daily_map[day] for day in days],
        "subjects": sorted(
            subject_map.values(),
            key=lambda item: (-item["minutes"], item["subject_name"]),
        ),
    }

"""第 2 周统计规则单测：连续天数、勋章判定、180 分钟提醒、按本地日聚合。

对应验收表 9 的硬数字，全部为纯函数，不依赖数据库与服务。
"""

import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analytics_metrics import (  # noqa: E402
    badge_decision,
    current_streak,
    local_study_date,
    minutes_by_local_day,
    reminder_decision,
)

TODAY = date(2026, 12, 2)


def days_ending_today(count):
    """从今天往回数 count 天的日期集合。"""
    return {TODAY - timedelta(days=offset) for offset in range(count)}


class LocalDayTest(unittest.TestCase):
    def test_utc_late_night_maps_to_next_local_day(self):
        # 2026-12-01 16:30 UTC = 2026-12-02 00:30 UTC+8
        self.assertEqual(
            local_study_date(datetime(2026, 12, 1, 16, 30)), date(2026, 12, 2)
        )

    def test_utc_just_before_midnight_stays(self):
        # 2026-12-01 15:59 UTC = 2026-12-01 23:59 UTC+8
        self.assertEqual(
            local_study_date(datetime(2026, 12, 1, 15, 59)), date(2026, 12, 1)
        )

    def test_aware_datetime_matches_naive(self):
        aware = datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc)
        self.assertEqual(local_study_date(aware), date(2026, 12, 2))

    def test_two_math_sessions_same_day_total_fifty(self):
        records = [
            {"started_at": datetime(2026, 12, 2, 0, 0), "minutes": 25},
            {"started_at": datetime(2026, 12, 2, 2, 0), "minutes": 25},
        ]
        totals = minutes_by_local_day(records)
        self.assertEqual(totals[date(2026, 12, 2)], 50)

    def test_zero_minutes_ignored(self):
        records = [{"started_at": datetime(2026, 12, 2, 0, 0), "minutes": 0}]
        self.assertEqual(minutes_by_local_day(records), {})


class StreakTest(unittest.TestCase):
    def test_seven_consecutive_days(self):
        length, start = current_streak(days_ending_today(7), TODAY)
        self.assertEqual(length, 7)
        self.assertEqual(start, TODAY - timedelta(days=6))

    def test_today_without_record_counts_from_yesterday(self):
        # T3.1 日期边界：今天这个自然日还没结束，今天暂无记录不算断签，从昨天往回数
        length, start = current_streak(days_ending_today(8).difference({TODAY}), TODAY)
        self.assertEqual((length, start), (7, TODAY - timedelta(days=7)))

    def test_yesterday_and_today_missing_breaks_streak(self):
        # 昨天与今天都没有记录 = 断签；更早的连续不再补算
        dates = {TODAY - timedelta(days=n) for n in (2, 3, 4, 5, 6, 7, 8)}
        self.assertEqual(current_streak(dates, TODAY), (0, None))

    def test_gap_restarts_from_day_after_gap(self):
        # 今天往回第 1、2、3 天有记录，第 4 天断签，第 5、6、7 天又有记录
        dates = {TODAY - timedelta(days=n) for n in (0, 1, 2, 4, 5, 6)}
        length, start = current_streak(dates, TODAY)
        self.assertEqual(length, 3)
        self.assertEqual(start, TODAY - timedelta(days=2))

    def test_empty_input(self):
        self.assertEqual(current_streak([], TODAY), (0, None))


class BadgeTest(unittest.TestCase):
    def test_seven_days_awards_once(self):
        decision = badge_decision(
            recorded_dates=days_ending_today(7),
            today_local=TODAY,
            awarded_start_dates=[],
        )
        self.assertTrue(decision["eligible"])
        self.assertTrue(decision["should_insert"])
        self.assertEqual(decision["streak_start_date"], TODAY - timedelta(days=6))

    def test_extending_streak_does_not_award_again(self):
        # 已经按 streak_start 颁发过，天数涨到 8 天仍不应再插一条
        start = TODAY - timedelta(days=7)
        decision = badge_decision(
            recorded_dates=days_ending_today(8),
            today_local=TODAY,
            awarded_start_dates=[start],
        )
        self.assertTrue(decision["eligible"])
        self.assertFalse(decision["should_insert"])

    def test_break_then_restart_does_not_backfill(self):
        # 第 4 天断签，之后的连续只有 3 天，不颁发
        dates = {TODAY - timedelta(days=n) for n in (0, 1, 2, 4, 5, 6)}
        decision = badge_decision(
            recorded_dates=dates,
            today_local=TODAY,
            awarded_start_dates=[],
        )
        self.assertEqual(decision["streak_days"], 3)
        self.assertFalse(decision["eligible"])
        self.assertFalse(decision["should_insert"])

    def test_new_streak_after_break_gets_its_own_badge(self):
        # 断签后重新连满 7 天：起始日期不同，属于新的连续期，应予颁发
        old_start = TODAY - timedelta(days=30)
        decision = badge_decision(
            recorded_dates=days_ending_today(7),
            today_local=TODAY,
            awarded_start_dates=[old_start],
        )
        self.assertTrue(decision["should_insert"])
        self.assertEqual(decision["streak_start_date"], TODAY - timedelta(days=6))

    def test_six_days_not_eligible(self):
        decision = badge_decision(
            recorded_dates=days_ending_today(6),
            today_local=TODAY,
            awarded_start_dates=[],
        )
        self.assertFalse(decision["eligible"])


class ReminderTest(unittest.TestCase):
    def test_179_minutes_no_reminder(self):
        self.assertFalse(reminder_decision(minutes_today=179, already_reminded=False))

    def test_180_minutes_reminds_once(self):
        self.assertTrue(reminder_decision(minutes_today=180, already_reminded=False))

    def test_181_minutes_silent_after_reminder(self):
        self.assertFalse(reminder_decision(minutes_today=181, already_reminded=True))

    def test_181_minutes_still_reminds_if_mark_missing(self):
        # 兜底：标记丢失时不能因为超过阈值就永远不提示
        self.assertTrue(reminder_decision(minutes_today=181, already_reminded=False))

    def test_no_minutes_no_reminder(self):
        self.assertFalse(reminder_decision(minutes_today=0, already_reminded=False))


if __name__ == "__main__":
    unittest.main()

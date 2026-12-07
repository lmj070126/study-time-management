"""T4.1 下周预估：最近 4 个已结束完整周的平均值、四舍五入、本周排除。

对应用户需求四.1/四.2：
- 下周分钟 = 最近 4 个完整周的平均值，四舍五入取整；
- 只取已结束的 4 个完整周，本周未结束的分钟不计入；
- 100 / 120 / 80 / 100 → 预估 100。
"""

import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analytics_metrics import (  # noqa: E402
    UTC_PLUS_8,
    _round_half_up,
    build_forecast,
    complete_week_windows,
    week_window,
)

TODAY = date(2026, 12, 7)  # 周一，本周窗口 12-07 ~ 12-13
# 最近 4 个完整周：11-09 / 11-16 / 11-23 / 11-30


def record(year, month, day, minutes, hour=9):
    """构造一条 started_at 落在指定 UTC+8 本地日的记录。"""
    started = datetime(year, month, day, hour, 0, tzinfo=UTC_PLUS_8)
    return {
        "started_at": started.astimezone(timezone.utc).replace(tzinfo=None),
        "minutes": minutes,
        "subject_id": 1,
    }


def seed_four_weeks():
    """种子数据里 demo6_s01 的四周：100 / 120 / 80 / 100。"""
    return [
        record(2026, 11, 10, 100),
        record(2026, 11, 17, 120),
        record(2026, 11, 24, 80),
        record(2026, 12, 1, 100),
    ]


class RoundHalfUpTest(unittest.TestCase):
    def test_half_rounds_up_not_to_even(self):
        # 内置 round 是银行家舍入：round(100.5) == 100，不符合需求的四舍五入。
        self.assertEqual(round(100.5), 100)
        self.assertEqual(_round_half_up(100.5), 101)
        self.assertEqual(_round_half_up(99.5), 100)
        self.assertEqual(_round_half_up(100.4), 100)
        self.assertEqual(_round_half_up(100.6), 101)


class CompleteWeekWindowsTest(unittest.TestCase):
    def test_four_windows_oldest_first(self):
        self.assertEqual(
            complete_week_windows(TODAY, 4),
            [
                (date(2026, 11, 9), date(2026, 11, 16)),
                (date(2026, 11, 16), date(2026, 11, 23)),
                (date(2026, 11, 23), date(2026, 11, 30)),
                (date(2026, 11, 30), date(2026, 12, 7)),
            ],
        )

    def test_current_week_is_never_a_complete_window(self):
        current_start, _ = week_window(TODAY)
        starts = [start for start, _ in complete_week_windows(TODAY, 4)]
        self.assertNotIn(current_start, starts)

    def test_windows_cross_year_boundary(self):
        new_year = date(2027, 1, 4)  # 周一
        windows = complete_week_windows(new_year, 4)
        self.assertEqual(windows[0][0], date(2026, 12, 7))
        self.assertEqual(windows[-1][1], date(2027, 1, 4))


class ForecastTest(unittest.TestCase):
    def build(self, records, weeks=4):
        return build_forecast(today_local=TODAY, records=records, weeks=weeks)

    def test_seed_100_120_80_100_forecast_is_100(self):
        forecast = self.build(seed_four_weeks())
        self.assertEqual([w["minutes"] for w in forecast["weeks"]], [100, 120, 80, 100])
        self.assertEqual(forecast["forecast_minutes"], 100)
        self.assertEqual(forecast["average_minutes"], 100.0)
        # 最近完整周是 11-30 那周的 100，因此差值为 0
        self.assertEqual(forecast["diff_vs_last_week"], 0)
        self.assertEqual(forecast["weeks"][-1]["start_date"], "2026-11-30")
        self.assertEqual(forecast["weeks"][-1]["end_date"], "2026-12-06")

    def test_current_week_minutes_do_not_affect_forecast(self):
        without_current = self.build(seed_four_weeks())
        with_current = self.build(seed_four_weeks() + [record(2026, 12, 7, 300)])
        self.assertEqual(without_current["forecast_minutes"], 100)
        self.assertEqual(with_current["forecast_minutes"], 100)
        self.assertEqual(with_current["current_week"]["minutes"], 300)
        self.assertFalse(with_current["current_week"]["included"])

    def test_rounding_uses_half_up(self):
        # 100 + 120 + 81 + 101 = 402；402 / 4 = 100.5 → 101
        records = [
            record(2026, 11, 10, 100),
            record(2026, 11, 17, 120),
            record(2026, 11, 24, 81),
            record(2026, 12, 1, 101),
        ]
        forecast = self.build(records)
        self.assertEqual(forecast["forecast_minutes"], 101)
        self.assertEqual(forecast["diff_vs_last_week"], 0)  # 101 - 101

    def test_empty_records_yield_zero(self):
        forecast = self.build([])
        self.assertEqual(forecast["forecast_minutes"], 0)
        self.assertEqual(forecast["average_minutes"], 0.0)
        self.assertEqual(forecast["diff_vs_last_week"], 0)
        self.assertEqual([w["minutes"] for w in forecast["weeks"]], [0, 0, 0, 0])

    def test_records_older_than_four_weeks_are_ignored(self):
        records = seed_four_weeks() + [record(2026, 10, 1, 999)]
        forecast = self.build(records)
        self.assertEqual(forecast["forecast_minutes"], 100)

    def test_monday_midnight_belongs_to_its_own_week(self):
        # 11-09 00:00 是第一个完整周的第一分钟，应计入 11-09 那周。
        records = [record(2026, 11, 9, 60, hour=0)] + seed_four_weeks()
        forecast = self.build(records)
        self.assertEqual(forecast["weeks"][0]["minutes"], 160)

    def test_diff_vs_last_week_can_be_negative(self):
        # 100/120/80/140：不满足整 4 周显示，但可验证差值符号。
        records = [
            record(2026, 11, 10, 100),
            record(2026, 11, 17, 120),
            record(2026, 11, 24, 80),
            record(2026, 12, 1, 140),
        ]
        forecast = self.build(records)
        self.assertEqual(forecast["forecast_minutes"], 110)  # 440/4
        self.assertEqual(forecast["diff_vs_last_week"], -30)  # 110 - 140

    def test_weeks_argument_is_honoured(self):
        forecast = self.build(seed_four_weeks(), weeks=2)
        self.assertEqual([w["minutes"] for w in forecast["weeks"]], [80, 100])
        self.assertEqual(forecast["forecast_minutes"], 90)

    def test_invalid_weeks_rejected(self):
        with self.assertRaises(ValueError):
            complete_week_windows(TODAY, 0)


if __name__ == "__main__":
    unittest.main()

"""周窗口与周报差值的纯函数单测（T2.1 跨周边界 + T2.5 周报）。"""

import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analytics_metrics import UTC_PLUS_8, build_weekly_report, week_window  # noqa: E402

TODAY = date(2026, 12, 3)  # 周四


def record(local_month, local_day, minutes, hour=9, year=2026):
    """构造一条 started_at 落在指定 UTC+8 本地日的记录。"""
    started = datetime(year, local_month, local_day, hour, 0, tzinfo=UTC_PLUS_8)
    return {"started_at": started.astimezone(timezone.utc).replace(tzinfo=None),
            "minutes": minutes, "subject_id": 1}


class WeekWindowTest(unittest.TestCase):
    def test_thursday_belongs_to_monday_started_week(self):
        self.assertEqual(week_window(TODAY), (date(2026, 11, 30), date(2026, 12, 7)))

    def test_monday_is_first_day_of_its_own_week(self):
        self.assertEqual(week_window(date(2026, 11, 30)),
                         (date(2026, 11, 30), date(2026, 12, 7)))

    def test_sunday_still_belongs_to_the_week_that_started_last_monday(self):
        self.assertEqual(week_window(date(2026, 12, 6)),
                         (date(2026, 11, 30), date(2026, 12, 7)))

    def test_week_window_crosses_month_boundary(self):
        # 2026-12-01 是周二，所在周从 11-30 开始，跨越了月份。
        self.assertEqual(week_window(date(2026, 12, 1)),
                         (date(2026, 11, 30), date(2026, 12, 7)))


class WeeklyReportTest(unittest.TestCase):
    def build(self, current, previous):
        return build_weekly_report(today_local=TODAY,
                                   current_records=current,
                                   previous_records=previous)

    def test_current_greater_than_previous_gives_positive_diff(self):
        report = self.build([record(12, 1, 120)], [record(11, 24, 100)])
        self.assertEqual(report["current_week"]["minutes"], 120)
        self.assertEqual(report["previous_week"]["minutes"], 100)
        self.assertEqual(report["diff_minutes"], 20)
        self.assertEqual(report["diff_ratio"], 20.0)
        self.assertEqual(report["trend"], "up")

    def test_current_smaller_than_previous_gives_negative_diff(self):
        report = self.build([record(12, 2, 80)], [record(11, 25, 100)])
        self.assertEqual(report["diff_minutes"], -20)
        self.assertEqual(report["diff_ratio"], -20.0)
        self.assertEqual(report["trend"], "down")

    def test_monday_boundary_record_counts_in_current_week(self):
        # 11-30 00:00（本地周一零点）属于本周，不属于上周。
        current = [record(11, 30, 30, hour=0)]
        previous = [record(11, 29, 70, hour=23)]
        report = self.build(current, previous)
        self.assertEqual(report["current_week"]["minutes"], 30)
        self.assertEqual(report["previous_week"]["minutes"], 70)
        self.assertEqual(report["diff_minutes"], -40)

    def test_no_previous_minutes_yields_null_ratio(self):
        report = self.build([record(12, 1, 50)], [])
        self.assertEqual(report["diff_minutes"], 50)
        self.assertIsNone(report["diff_ratio"])
        self.assertEqual(report["trend"], "up")

    def test_empty_week_is_zero_not_null(self):
        report = self.build([], [])
        self.assertEqual(report["current_week"]["minutes"], 0)
        self.assertEqual(report["current_week"]["sessions"], 0)
        self.assertEqual(report["diff_minutes"], 0)
        self.assertEqual(report["trend"], "flat")

    def test_display_end_date_is_sunday_of_the_same_week(self):
        report = self.build([], [])
        self.assertEqual(report["current_week"]["start_date"], "2026-11-30")
        self.assertEqual(report["current_week"]["end_date"], "2026-12-06")
        self.assertEqual(report["previous_week"]["start_date"], "2026-11-23")
        self.assertEqual(report["previous_week"]["end_date"], "2026-11-29")


if __name__ == "__main__":
    unittest.main()

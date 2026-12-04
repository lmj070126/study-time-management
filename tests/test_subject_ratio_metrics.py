"""科目占比口径单测：验收表 9 的三组数字 + 云端本地一致性。"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "cloud" / "subject_ratio"))

from app.analytics_metrics import subject_totals  # noqa: E402
import index as cloud_function  # noqa: E402

MATH = {"subject_id": 1, "subject_name": "数学"}
ENGLISH = {"subject_id": 2, "subject_name": "英语"}


def record(subject, minutes):
    return {
        "subject_id": subject["subject_id"],
        "subject_name": subject["subject_name"],
        "minutes": minutes,
        "rating": 5,
    }


class SubjectTotalsTest(unittest.TestCase):
    def test_two_math_sessions_total_fifty(self):
        items = subject_totals([record(MATH, 25), record(MATH, 25)])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["minutes"], 50)
        self.assertEqual(items[0]["ratio"], 100.0)

    def test_only_math_is_one_hundred_percent(self):
        items = subject_totals([record(MATH, 30)])
        self.assertEqual(items[0]["ratio"], 100.0)

    def test_math_sixty_english_forty(self):
        items = subject_totals([record(MATH, 60), record(ENGLISH, 40)])
        by_name = {item["subject_name"]: item for item in items}
        self.assertEqual(by_name["数学"]["ratio"], 60.0)
        self.assertEqual(by_name["英语"]["ratio"], 40.0)
        self.assertEqual(sum(item["ratio"] for item in items), 100.0)

    def test_empty_week_returns_empty_list_not_nan(self):
        self.assertEqual(subject_totals([]), [])

    def test_zero_minutes_record_is_dropped(self):
        self.assertEqual(subject_totals([record(MATH, 0)]), [])

    def test_cloud_and_local_agree(self):
        rows = [
            {"subject_id": 1, "subject_name": "数学", "minutes": 60},
            {"subject_id": 2, "subject_name": "英语", "minutes": 40},
            {"subject_id": 3, "subject_name": "计算机", "minutes": 0},
        ]
        local = subject_totals(rows)
        payload = [
            {"subject_id": i["subject_id"], "subject_name": i["subject_name"],
             "minutes": i["minutes"]}
            for i in local
        ]
        cloud = cloud_function.handler({"student_id": 7, "records": payload}, None)
        self.assertEqual(cloud["status"], "ok")
        self.assertEqual(cloud["total_minutes"], sum(i["minutes"] for i in local))
        self.assertEqual(cloud["subjects"], local)

    def test_cloud_empty_week(self):
        cloud = cloud_function.handler({"student_id": 7, "records": []}, None)
        self.assertEqual(cloud["total_minutes"], 0)
        self.assertEqual(cloud["subjects"], [])


class MismatchAlertTest(unittest.TestCase):
    """云端与本地不一致时必须报警，但不得替换展示结果。"""

    def test_mismatch_logs_error(self):
        from app.analytics import _warn_if_mismatch

        cloud = [{"subject_id": 1, "subject_name": "数学", "minutes": 60}]
        local = [{"subject_id": 1, "subject_name": "数学", "minutes": 50}]
        with self.assertLogs("uvicorn.error", level="ERROR") as captured:
            _warn_if_mismatch(7, cloud, local)
        self.assertIn("不一致", captured.output[0])

    def test_match_logs_nothing(self):
        import logging

        from app.analytics import _warn_if_mismatch

        same = [{"subject_id": 1, "subject_name": "数学", "minutes": 50}]
        collected = []
        handler = logging.Handler()
        handler.emit = lambda record: collected.append(record.getMessage())
        logger = logging.getLogger("uvicorn.error")
        logger.addHandler(handler)
        try:
            _warn_if_mismatch(7, same, same)
        finally:
            logger.removeHandler(handler)
        self.assertEqual(collected, [])


if __name__ == "__main__":
    unittest.main()

"""T4.2 周报导出：CSV 内容、仅本人、4 人班可下载、与页面数据自洽。

前置条件：MySQL 与 FastAPI 已启动，种子数据已灌入（demo6_s01 四周 100/120/80/100）。

运行：
    set DEMO_PASSWORD=<demo 账号密码>
    python -m unittest tests.test_weekly_export -v
"""

import math
import os
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from tests.test_http_helpers import BASE_URL, login  # noqa: E402

STUDENT = os.getenv("EXPORT_STUDENT", "demo6_s01")
TEACHER = os.getenv("EXPORT_TEACHER", "demo_teacher6")
SMALL_CLASS_STUDENT = os.getenv("EXPORT_SMALL_STUDENT", "demo4_s01")


def download_export(token):
    """返回 (status, content_type, disposition, text)。"""
    request = Request(
        BASE_URL + "/api/analytics/weekly-report/export",
        headers={"Authorization": "Bearer " + token},
    )
    try:
        with urlopen(request, timeout=20) as response:
            return (
                response.status,
                response.headers.get("Content-Type", ""),
                response.headers.get("Content-Disposition", ""),
                response.read().decode("utf-8"),
            )
    except HTTPError as err:
        return (
            err.code,
            err.headers.get("Content-Type", ""),
            err.headers.get("Content-Disposition", "") or "",
            err.read().decode("utf-8"),
        )


def parse_week_rows(text):
    """从 CSV 里取出「二、最近 4 个完整周」的 4 行，返回各周分钟。"""
    minutes = []
    for line in text.splitlines():
        parts = line.split(",")
        if len(parts) >= 5 and parts[0].isdigit() and parts[1].count("-") == 2:
            minutes.append(int(parts[3]))
    return minutes


def parse_value(text, key):
    for line in text.splitlines():
        parts = line.split(",")
        if parts[0] == key and len(parts) > 1:
            return parts[1]
    return None


class WeeklyExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise unittest.SkipTest("未设置 DEMO_PASSWORD 环境变量")
        cls.student_token, body = login(STUDENT, password)
        if not cls.student_token:
            raise unittest.SkipTest(f"{STUDENT} 登录失败：{body}")
        cls.teacher_token, _ = login(TEACHER, password)
        cls.small_token, _ = login(SMALL_CLASS_STUDENT, password)

    def test_student_gets_csv_attachment(self):
        status, content_type, disposition, text = download_export(self.student_token)
        self.assertEqual(status, 200)
        self.assertIn("text/csv", content_type)
        self.assertIn("attachment", disposition)
        self.assertIn(".csv", disposition)
        self.assertIn("学生学习时间周报", text)
        self.assertIn("二、最近 4 个完整周", text)

    def test_export_lists_four_complete_weeks(self):
        _, _, _, text = download_export(self.student_token)
        week_minutes = parse_week_rows(text)
        self.assertEqual(len(week_minutes), 4, f"应含 4 个完整周，实际 {week_minutes}")

    def test_export_forecast_matches_four_week_average(self):
        _, _, _, text = download_export(self.student_token)
        week_minutes = parse_week_rows(text)
        shown = int(parse_value(text, "预估值（4 周平均四舍五入）"))
        expected = math.floor(sum(week_minutes) / 4 + 0.5)
        self.assertEqual(shown, expected,
                         f"导出预估值应等于 {week_minutes} 的均值四舍五入 = {expected}")

    def test_export_states_current_week_excluded(self):
        _, _, _, text = download_export(self.student_token)
        self.assertIn("本周进行中分钟（不计入预估）", text)
        self.assertIn("本周进行中，不计入下周预估", text)

    def test_export_contains_scope_note(self):
        _, _, _, text = download_export(self.student_token)
        self.assertIn("仅本人数据", text)
        self.assertIn("不含同班其他同学的分钟数", text)

    def test_teacher_is_forbidden(self):
        status, _, _, _ = download_export(self.teacher_token)
        self.assertEqual(status, 403)

    def test_small_class_student_can_still_export(self):
        # 4 人班不足 5 人：班主任看不到汇总，但学生本人仍可导出自己的周报。
        status, content_type, _, text = download_export(self.small_token)
        self.assertEqual(status, 200)
        self.assertIn("text/csv", content_type)
        self.assertIn(SMALL_CLASS_STUDENT, text)
        self.assertIn("本周进行中分钟（不计入预估）", text)


if __name__ == "__main__":
    unittest.main()

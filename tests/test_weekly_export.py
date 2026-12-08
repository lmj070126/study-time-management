"""T4.2 周报导出：CSV 与 Excel（xlsx）两种格式。

前置条件：MySQL 与 FastAPI 已启动，种子数据已灌入（demo6_s01 四周 100/120/80/100）。

运行：
    set DEMO_PASSWORD=<demo 账号密码>
    python -m unittest tests.test_weekly_export -v
"""

import io
import math
import os
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from tests.test_http_helpers import BASE_URL, login  # noqa: E402

STUDENT = os.getenv("EXPORT_STUDENT", "demo6_s01")
TEACHER = os.getenv("EXPORT_TEACHER", "demo_teacher6")
SMALL_CLASS_STUDENT = os.getenv("EXPORT_SMALL_STUDENT", "demo4_s01")

EXPORT_PATH = "/api/analytics/weekly-report/export"


def download_export(token, fmt="csv"):
    """返回 (status, content_type, disposition, body_bytes)。"""
    url = BASE_URL + EXPORT_PATH
    if fmt:
        url += f"?format={fmt}"
    request = Request(url, headers={"Authorization": "Bearer " + token})
    try:
        with urlopen(request, timeout=20) as response:
            return (
                response.status,
                response.headers.get("Content-Type", ""),
                response.headers.get("Content-Disposition", "") or "",
                response.read(),
            )
    except HTTPError as err:
        return (
            err.code,
            err.headers.get("Content-Type", ""),
            err.headers.get("Content-Disposition", "") or "",
            err.read(),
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


class WeeklyExportCsvTest(unittest.TestCase):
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

    def text(self, fmt="csv"):
        _, _, _, body = download_export(self.student_token, fmt)
        return body.decode("utf-8")

    def test_student_gets_csv_attachment(self):
        status, content_type, disposition, body = download_export(self.student_token, "csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", content_type)
        self.assertIn("attachment", disposition)
        self.assertIn(".csv", disposition)
        text = body.decode("utf-8")
        self.assertIn("学生学习时间周报", text)
        self.assertIn("二、最近 4 个完整周", text)

    def test_export_lists_four_complete_weeks(self):
        week_minutes = parse_week_rows(self.text())
        self.assertEqual(len(week_minutes), 4, f"应含 4 个完整周，实际 {week_minutes}")

    def test_export_forecast_matches_four_week_average(self):
        text = self.text()
        week_minutes = parse_week_rows(text)
        shown = int(parse_value(text, "预估值（4 周平均四舍五入）"))
        expected = math.floor(sum(week_minutes) / 4 + 0.5)
        self.assertEqual(shown, expected,
                         f"导出预估值应等于 {week_minutes} 的均值四舍五入 = {expected}")

    def test_export_states_current_week_excluded(self):
        text = self.text()
        self.assertIn("本周进行中分钟（不计入预估）", text)
        self.assertIn("本周进行中，不计入下周预估", text)

    def test_export_contains_scope_note(self):
        text = self.text()
        self.assertIn("仅本人数据", text)
        self.assertIn("不含同班其他同学的分钟数", text)

    def test_teacher_is_forbidden(self):
        status, _, _, _ = download_export(self.teacher_token, "csv")
        self.assertEqual(status, 403)

    def test_small_class_student_can_still_export(self):
        # 4 人班不足 5 人：班主任看不到汇总，但学生本人仍可导出自己的周报。
        status, content_type, _, body = download_export(self.small_token, "csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", content_type)
        text = body.decode("utf-8")
        self.assertIn(SMALL_CLASS_STUDENT, text)
        self.assertIn("本周进行中分钟（不计入预估）", text)


class WeeklyExportXlsxTest(unittest.TestCase):
    """xlsx 格式：带列宽，Excel 打开时前三列不会挤在一起。"""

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

    def workbook(self, token=None):
        status, content_type, disposition, body = download_export(
            token or self.student_token, "xlsx")
        return status, content_type, disposition, body

    def test_student_gets_xlsx_attachment(self):
        status, content_type, disposition, body = self.workbook()
        self.assertEqual(status, 200)
        self.assertIn("spreadsheetml.sheet", content_type)
        self.assertIn("attachment", disposition)
        self.assertIn(".xlsx", disposition)
        self.assertGreater(len(body), 1000, "xlsx 应有实际内容")

    def test_xlsx_has_column_widths_and_title(self):
        _, _, _, body = self.workbook()
        sheet = load_workbook(io.BytesIO(body)).active
        self.assertEqual(sheet.title, "学习周报")
        self.assertEqual(sheet["A1"].value, "学生学习时间周报（仅本人数据）")
        # 前三列必须设过列宽，否则 Excel 打开时内容会被挤压
        for column, minimum in (("A", 20), ("B", 12), ("C", 12)):
            width = sheet.column_dimensions[column].width
            self.assertIsNotNone(width, f"{column} 列应设置列宽")
            self.assertGreaterEqual(width, minimum,
                                    f"{column} 列宽应不小于 {minimum}，实际 {width}")

    def test_xlsx_lists_four_weeks_and_forecast(self):
        _, _, _, body = self.workbook()
        sheet = load_workbook(io.BytesIO(body)).active
        week_minutes = []
        forecast = None
        for row in sheet.iter_rows(values_only=True):
            cells = list(row)
            if not cells:
                continue
            first = cells[0]
            if isinstance(first, int) and len(cells) >= 4 and isinstance(cells[1], str):
                if cells[1].count("-") == 2:
                    week_minutes.append(int(cells[3]))
            if first == "预估值（4 周平均四舍五入）":
                forecast = int(cells[1])
        self.assertEqual(len(week_minutes), 4, f"应含 4 个完整周，实际 {week_minutes}")
        expected = math.floor(sum(week_minutes) / 4 + 0.5)
        self.assertEqual(forecast, expected,
                         f"xlsx 预估值应等于 {week_minutes} 的均值四舍五入 = {expected}")

    def test_teacher_is_forbidden(self):
        status, _, _, _ = self.workbook(self.teacher_token)
        self.assertEqual(status, 403)

    def test_small_class_student_can_export(self):
        status, content_type, _, body = self.workbook(self.small_token)
        self.assertEqual(status, 200)
        self.assertIn("spreadsheetml.sheet", content_type)
        self.assertGreater(len(body), 1000)


if __name__ == "__main__":
    unittest.main()

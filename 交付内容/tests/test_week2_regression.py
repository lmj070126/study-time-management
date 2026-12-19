"""第 2 周联调回归（T2.6）：占比、差值、提醒三条链路走真实 HTTP。

四个用例组，对应计划表 5「第 1 批测试用例（约 4 组）」：

1. 科目占比：两段数学 50 分钟 → 100%；数学 60 + 英语 40 → 60%/40%；
2. 周报差值：本周 120 / 上周 100 → +20；本周 80 / 上周 100 → -20；
3. 休息提醒：179 不提示、180 提示一次、181 不再提示；
4. 降级与边界：云端 error 只返回 503 与提示语（无数字）、教师越权 403、周报不含同班他人分钟。

前置条件：MySQL 与 FastAPI 已启动，云函数替身监听 9101，demo4_s04 可登录。
用例直接读写数据库来精确构造分钟数，每个用例前后都会清掉自己的痕迹，
所以不会污染种子数据，也不依赖执行顺序。

运行（密码走环境变量，不写进仓库）：
    set DEMO_PASSWORD=<demo 账号密码>
    python -m unittest tests.test_week2_regression -v
"""

import json
import os
import sys
import unittest
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402

from app.cloud_client import _timeout_seconds  # noqa: E402
from app.database import engine  # noqa: E402

from tests.test_http_helpers import api, login  # noqa: E402

STUDENT = os.getenv("REGRESSION_STUDENT", "demo4_s04")
NEIGHBOUR = os.getenv("REGRESSION_NEIGHBOUR", "demo4_s03")
TEACHER = os.getenv("REGRESSION_TEACHER", "demo_teacher4")

MODE_FILE = ROOT / "cloud" / "subject_ratio" / "mode.txt"
UTC_PLUS_8 = timezone(timedelta(hours=8))

MATH_ID, ENGLISH_ID = 1, 2


def user_id(username: str) -> int:
    """按用户名取 id，避免写死数字后悄悄测错对象。"""
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT id FROM users WHERE username = :u"), {"u": username}
        ).scalar_one()


def today_local() -> date:
    return datetime.now(UTC_PLUS_8).date()


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def clear_student(sid: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "DELETE FROM daily_reminders WHERE student_id = :sid"), {"sid": sid})
        conn.execute(text(
            "DELETE FROM study_records WHERE student_id = :sid"), {"sid": sid})
        conn.execute(text(
            "DELETE FROM focus_sessions WHERE student_id = :sid"), {"sid": sid})


class Week2RegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise unittest.SkipTest("未设置 DEMO_PASSWORD 环境变量")
        cls.token, body = login(STUDENT, password)
        if not cls.token:
            raise unittest.SkipTest(f"{STUDENT} 登录失败：{body}")
        cls.password = password
        cls.student_id = user_id(STUDENT)
        cls.neighbour_id = user_id(NEIGHBOUR)
        cls.task_id = cls._make_task(cls.student_id)
        # 云函数替身没起就直接跳过，避免把环境问题误报成代码缺陷
        try:
            cls.has_stub = api("POST", "http://127.0.0.1:9101/", {
                "student_id": 1,
                "records": [{"subject_id": 1, "subject_name": "数学", "minutes": 1}],
            })[0] == 200
        except OSError:
            cls.has_stub = False
        if not cls.has_stub:
            raise unittest.SkipTest("云函数替身 9101 未启动")

    @classmethod
    def tearDownClass(cls):
        clear_student(cls.student_id)
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM tasks WHERE id = :tid"),
                         {"tid": cls.task_id})

    def setUp(self):
        MODE_FILE.write_text("ok", encoding="utf-8")
        clear_student(self.student_id)

    def tearDown(self):
        MODE_FILE.write_text("ok", encoding="utf-8")
        clear_student(self.student_id)

    # ---------- 构造数据 ----------

    @staticmethod
    def _make_task(student_id: str) -> int:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO tasks (student_id, subject_id, title, status)
                VALUES (:sid, :sub, '[REG] 第2周回归', 'in_progress')
            """), {"sid": student_id, "sub": MATH_ID})
            return conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

    def add_records(self, specs, task_id=None, student_id=None):
        """specs: [(subject_id, minutes, 本地日期, 起始小时)]，写会话与记录各一条。"""
        tid = task_id or self.task_id
        sid = student_id or self.student_id
        for subject_id, minutes, local_day, hour in specs:
            start_local = datetime.combine(local_day, time(hour, 0), tzinfo=UTC_PLUS_8)
            start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
            end_utc = start_utc + timedelta(minutes=minutes)
            with engine.begin() as conn:
                conn.execute(text("""
                    INSERT INTO focus_sessions
                        (student_id, task_id, planned_minutes, rest_minutes,
                         started_at, ended_at, status)
                    VALUES (:sid, :tid, :mins, 5, :st, :en, 'completed')
                """), {"sid": sid, "tid": tid, "mins": minutes,
                       "st": start_utc, "en": end_utc})
                session_id = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
                conn.execute(text("""
                    INSERT INTO study_records
                        (focus_session_id, student_id, subject_id,
                         started_at, ended_at, minutes, rating)
                    VALUES (:fid, :sid, :sub, :st, :en, :mins, 5)
                """), {"fid": session_id, "sid": sid,
                       "sub": subject_id, "st": start_utc, "en": end_utc,
                       "mins": minutes})

    # ---------- 用例组 1：科目占比 ----------

    def test_ratio_two_math_segments_make_hundred_percent(self):
        today = today_local()
        self.add_records([(MATH_ID, 25, today, 8), (MATH_ID, 25, today, 9)])
        status, body = api("GET", "/api/analytics/subject-ratio", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["total_minutes"], 50)
        self.assertEqual(len(body["subjects"]), 1)
        self.assertEqual(body["subjects"][0]["subject_name"], "数学")
        self.assertEqual(body["subjects"][0]["minutes"], 50)
        self.assertEqual(body["subjects"][0]["ratio"], 100.0)
        self.assertEqual(body["source"], "cloud")

    def test_ratio_splits_sixty_forty(self):
        today = today_local()
        self.add_records([(MATH_ID, 60, today, 8), (ENGLISH_ID, 40, today, 10)])
        status, body = api("GET", "/api/analytics/subject-ratio", token=self.token)
        self.assertEqual(status, 200, body)
        ratios = {item["subject_name"]: item["ratio"] for item in body["subjects"]}
        self.assertEqual(ratios["数学"], 60.0)
        self.assertEqual(ratios["英语"], 40.0)
        # 按分钟降序，数学在前
        self.assertEqual(body["subjects"][0]["subject_name"], "数学")

    # ---------- 用例组 2：周报差值 ----------

    def test_weekly_diff_positive_when_current_week_is_larger(self):
        today = today_local()
        this_monday = monday_of(today)
        last_week_start = this_monday - timedelta(days=7)
        self.add_records([(MATH_ID, 120, this_monday, 9)])
        self.add_records([(MATH_ID, 100, last_week_start, 9)])
        status, body = api("GET", "/api/analytics/weekly-report", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["current_week"]["minutes"], 120)
        self.assertEqual(body["previous_week"]["minutes"], 100)
        self.assertEqual(body["diff_minutes"], 20)
        self.assertEqual(body["diff_ratio"], 20.0)
        self.assertEqual(body["trend"], "up")

    def test_weekly_diff_negative_when_current_week_is_smaller(self):
        today = today_local()
        this_monday = monday_of(today)
        last_week_start = this_monday - timedelta(days=7)
        self.add_records([(MATH_ID, 80, this_monday, 9)])
        self.add_records([(MATH_ID, 100, last_week_start, 9)])
        status, body = api("GET", "/api/analytics/weekly-report", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["diff_minutes"], -20)
        self.assertEqual(body["diff_ratio"], -20.0)
        self.assertEqual(body["trend"], "down")

    # ---------- 用例组 3：休息提醒 179 / 180 / 181 ----------

    def test_break_reminder_only_fires_when_crossing_180(self):
        today = today_local()
        self.add_records([(MATH_ID, 179, today, 8)])

        status, body = api("POST", "/api/reminders/break-check", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["minutes_today"], 179)
        self.assertFalse(body["should_remind"], "179 分钟不应提示")

        self.add_records([(MATH_ID, 1, today, 12)])
        status, body = api("POST", "/api/reminders/break-check", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["minutes_today"], 180)
        self.assertTrue(body["should_remind"], "180 分钟应提示一次")

        self.add_records([(MATH_ID, 1, today, 13)])
        status, body = api("POST", "/api/reminders/break-check", token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["minutes_today"], 181)
        self.assertFalse(body["should_remind"], "181 分钟不应再次提示")
        self.assertTrue(body["already_reminded"])

        status, today_body = api("GET", "/api/reminders/today", token=self.token)
        self.assertEqual(status, 200, today_body)
        self.assertTrue(today_body["already_reminded"])
        self.assertEqual(today_body["remaining_minutes"], 0)

    # ---------- 用例组 4：降级与边界 ----------

    def test_cloud_error_returns_degraded_message_without_numbers(self):
        today = today_local()
        self.add_records([(MATH_ID, 50, today, 8)])
        MODE_FILE.write_text("error", encoding="utf-8")

        status, body = api("GET", "/api/analytics/subject-ratio", token=self.token)
        self.assertEqual(status, 503, body)
        self.assertEqual(body.get("detail"), "统计暂不可用")
        self.assertNotIn("subjects", body)
        self.assertNotIn("total_minutes", body)
        # 响应里不应出现任何分钟数字
        self.assertNotIn("50", json.dumps(body, ensure_ascii=False))

    def test_cloud_slow_timeout_returns_degraded_message_without_numbers(self):
        # T2.2：替身 slow 模式延迟 6s，后端 CLOUD_TIMEOUT_SECONDS=3 应先超时，
        # 路由返回 503 与"统计暂不可用"，响应体不含 subjects/total_minutes 等数字。
        if _timeout_seconds() >= 6:
            self.skipTest("后端超时≥替身延迟(6s)，slow 模式不会触发超时")
        today = today_local()
        self.add_records([(MATH_ID, 50, today, 8)])
        MODE_FILE.write_text("slow", encoding="utf-8")

        status, body = api("GET", "/api/analytics/subject-ratio",
                           token=self.token, timeout=10)
        self.assertEqual(status, 503, body)
        self.assertEqual(body.get("detail"), "统计暂不可用")
        self.assertNotIn("subjects", body)
        self.assertNotIn("total_minutes", body)
        self.assertNotIn("50", json.dumps(body, ensure_ascii=False))

    def test_teacher_cannot_read_any_week2_endpoint(self):
        token, body = login(TEACHER, self.password)
        if not token:
            self.skipTest(f"教师账号登录失败：{body}")
        for path in ("/api/analytics/subject-ratio",
                     "/api/analytics/weekly-report",
                     "/api/badges",
                     "/api/reminders/today"):
            status, resp = api("GET", path, token=token)
            self.assertEqual(status, 403, f"{path} 应拒绝教师访问，实际 {status} {resp}")

    def test_weekly_report_excludes_classmates_minutes(self):
        today = today_local()
        self.add_records([(MATH_ID, 30, today, 8)])
        # 同班同学在同一周有一条 999 分钟记录（先建任务再写会话）
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO tasks (student_id, subject_id, title, status)
                VALUES (:sid, :sub, '[REG] 他人记录', 'done')
            """), {"sid": self.neighbour_id, "sub": MATH_ID})
            neighbour_task = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
        try:
            self.add_records([(MATH_ID, 999, today, 9)],
                             task_id=neighbour_task, student_id=self.neighbour_id)
            status, body = api("GET", "/api/analytics/weekly-report",
                               token=self.token)
            self.assertEqual(status, 200, body)
            self.assertEqual(body["current_week"]["minutes"], 30,
                             "周报不应包含同班他人的分钟")
            self.assertEqual(body["current_week"]["sessions"], 1)
            self.assertEqual(body["scope"], "self")
        finally:
            with engine.begin() as conn:
                conn.execute(text(
                    "DELETE FROM study_records WHERE student_id = :sid"),
                    {"sid": self.neighbour_id})
                conn.execute(text(
                    "DELETE FROM focus_sessions WHERE student_id = :sid"),
                    {"sid": self.neighbour_id})
                conn.execute(text("DELETE FROM tasks WHERE id = :tid"),
                             {"tid": neighbour_task})

    def test_ratio_and_weekly_agree_on_current_week_total(self):
        """占比接口的近 7 天总分钟不应小于本周分钟，两处口径不互相打架。"""
        today = today_local()
        this_monday = monday_of(today)
        self.add_records([(MATH_ID, 45, this_monday, 9)])
        self.add_records([(ENGLISH_ID, 15, today, 10)])
        s1, ratio = api("GET", "/api/analytics/subject-ratio", token=self.token)
        s2, weekly = api("GET", "/api/analytics/weekly-report", token=self.token)
        self.assertEqual((s1, s2), (200, 200))
        self.assertEqual(ratio["total_minutes"], 60)
        self.assertEqual(weekly["current_week"]["minutes"], 60)


if __name__ == "__main__":
    unittest.main()

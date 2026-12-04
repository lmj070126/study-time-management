"""休息提醒接口集成测试（需本地 FastAPI 与 MySQL 运行、demo 账号可登录）。

验证四件事：
1. 返回字段完整，阈值常量是 180；
2. 未达阈值的账号不会被提示（避免把 0 分钟也当成交给前端）；
3. 已提示过的账号重复检查不会二次提示（幂等由服务端标记保证）；
4. 教师角色越权调用被拒。
"""

import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
# 0 分钟账号，用于验证“未达阈值不提示”
FRESH_STUDENT = os.getenv("REMINDER_FRESH_STUDENT", "demo4_s02")
# 用于验证“已提示过就不再提示”，标记由用例自己造，不依赖当天手工操作留下的状态
REMINDED_STUDENT = os.getenv("REMINDER_REMINDED_STUDENT", "demo4_s01")
UTC_PLUS_8 = timezone(timedelta(hours=8))


def api(method, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def login(username, password):
    status, body = api("POST", "/api/auth/login",
                       {"username": username, "password": password})
    if status != 200:
        return None, body
    return body["access_token"], body


class ReminderApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        cls.tokens = {}
        for name in (FRESH_STUDENT, REMINDED_STUDENT):
            token, body = login(name, password)
            if token:
                cls.tokens[name] = token
        if not cls.tokens:
            raise unittest.SkipTest("demo 学生账号登录失败，跳过")

    def token(self, username):
        token = self.tokens.get(username)
        if not token:
            self.skipTest(f"{username} 登录失败")
        return token

    def test_check_returns_full_contract(self):
        status, body = api("POST", "/api/reminders/break-check",
                           token=self.token(FRESH_STUDENT))
        self.assertEqual(status, 200, body)
        for key in ("should_remind", "minutes_today", "threshold_minutes",
                    "reminder_type", "already_reminded", "today"):
            self.assertIn(key, body)
        self.assertEqual(body["threshold_minutes"], 180)
        self.assertEqual(body["reminder_type"], "break_180")
        self.assertIsInstance(body["should_remind"], bool)

    def test_below_threshold_never_reminds(self):
        token = self.token(FRESH_STUDENT)
        status, status_body = api("GET", "/api/reminders/today", token=token)
        self.assertEqual(status, 200, status_body)
        if status_body["minutes_today"] >= 180:
            self.skipTest(f"{FRESH_STUDENT} 今日已达阈值，不适合本用例")
        status, body = api("POST", "/api/reminders/break-check", token=token)
        self.assertEqual(status, 200, body)
        self.assertFalse(body["should_remind"],
                         f"{body['minutes_today']} 分钟不应触发提示")

    def test_status_remaining_minutes_matches_threshold(self):
        status, body = api("GET", "/api/reminders/today",
                           token=self.token(FRESH_STUDENT))
        self.assertEqual(status, 200, body)
        expected = max(0, body["threshold_minutes"] - body["minutes_today"])
        self.assertEqual(body["remaining_minutes"], expected)

    def test_repeated_check_does_not_remind_twice(self):
        """幂等：今天已有提示标记时，再检查一次也不应再次提示。

        标记由用例自己插入，跑完删掉，不依赖前一天留下的数据。
        """
        username = REMINDED_STUDENT
        token = self.token(username)
        today = datetime.now(UTC_PLUS_8).date().isoformat()
        try:
            with engine.begin() as conn:
                sid = conn.execute(
                    text("SELECT id FROM users WHERE username = :u"),
                    {"u": username}).scalar_one()
                existed = conn.execute(
                    text("SELECT 1 FROM daily_reminders WHERE student_id = :sid "
                         "AND study_date = :d AND reminder_type = 'break_180'"),
                    {"sid": sid, "d": today}).scalar()
                if not existed:
                    conn.execute(
                        text("INSERT INTO daily_reminders "
                             "(student_id, study_date, reminder_type) "
                             "VALUES (:sid, :d, 'break_180')"),
                        {"sid": sid, "d": today})
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"数据库不可用，跳过：{exc}")

        try:
            status, body = api("POST", "/api/reminders/break-check", token=token)
            self.assertEqual(status, 200, body)
            self.assertTrue(body["already_reminded"],
                            "已存在当天标记时应返回 already_reminded=true")
            self.assertFalse(body["should_remind"], "同一天不应再次提示")
        finally:
            if not existed:
                with engine.begin() as conn:
                    conn.execute(
                        text("DELETE FROM daily_reminders WHERE student_id = :sid "
                             "AND study_date = :d AND reminder_type = 'break_180'"),
                        {"sid": sid, "d": today})

    def test_teacher_cannot_call_reminder(self):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        token, body = login("demo_teacher6", password)
        if not token:
            self.skipTest(f"教师账号登录失败：{body}")
        status, body = api("POST", "/api/reminders/break-check", token=token)
        self.assertEqual(status, 403, body)


if __name__ == "__main__":
    unittest.main()

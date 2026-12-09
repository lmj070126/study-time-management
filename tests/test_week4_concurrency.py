"""T4.3 并发与降级专项：定时/手工同时触发、云函数超时降级、两段专注并发结束。

计划 T4.3 要求补的四类场景：
1. 定时触发与手工触发**同时**发生（此前只做了串行 dry-run 的 digest 对比）；
2. 云函数**超时**降级（此前只测了 error 与 badjson，没测 slow）；
3. 两段专注并发结束（架构上同一学生只允许一个活跃会话，因此补测
   「两个学生同时结束」以及「同一学生第二个开始被拒」两种情况）；
4. 双击结束已有 `test_focus_concurrency.py` 覆盖，这里不重复。

前置条件：MySQL、FastAPI、9101/9102 两个替身都在运行，backend/.env 里有
SCHEDULE_TOKEN 与 CLOUD_DAILY_SCAN_URL。测试自己造数据并清理。

运行：
    set DEMO_PASSWORD=<演示密码>
    python -m unittest tests.test_week4_concurrency -v
"""

import json
import os
import sys
import threading
import time
import unittest
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

# 让 SCHEDULE_TOKEN / CLOUD_DAILY_SCAN_URL 从 backend/.env 读出来，
# 测试不依赖调用方手动 export。
load_dotenv(ROOT / "backend" / ".env")

from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
RATIO_MODE = ROOT / "cloud" / "subject_ratio" / "mode.txt"
SCAN_MODE = ROOT / "cloud" / "daily_scan" / "mode.txt"
UTC_PLUS_8 = timezone(timedelta(hours=8))
TODAY = datetime.now(UTC_PLUS_8).date()
PASSWORD = os.getenv("DEMO_PASSWORD")

SCAN_STUDENT = os.getenv("CONCURRENCY_SCAN_STUDENT", "demo4_s02")
STUDENT_A = os.getenv("CONCURRENCY_STUDENT_A", "demo4_s01")
STUDENT_B = os.getenv("CONCURRENCY_STUDENT_B", "demo4_s02")
RATIO_STUDENT = os.getenv("CONCURRENCY_RATIO_STUDENT", "demo6_s01")

SCAN_TASK_TITLE = "[CHECK] week4 concurrency seed"
DONE_TASK_TITLE = "[CHECK] week4 concurrent complete"


def api(method, path, body=None, token=None, headers=None, timeout=40):
    merged = {"Accept": "application/json"}
    if body is not None:
        merged["Content-Type"] = "application/json"
    if token:
        merged["Authorization"] = "Bearer " + token
    if headers:
        merged.update(headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(BASE_URL + path, data=data, headers=merged, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def login(username):
    if not PASSWORD:
        raise unittest.SkipTest("未设置 DEMO_PASSWORD 环境变量")
    status, body = api("POST", "/api/auth/login",
                       {"username": username, "password": PASSWORD})
    if status != 200:
        raise unittest.SkipTest(f"{username} 登录失败：{body}")
    return body["access_token"]


def scan(body, token):
    return api("POST", "/api/internal/badges/scan", body,
               headers={"X-Schedule-Token": token})


def set_mode(path: Path, mode: str) -> None:
    path.write_text(mode, encoding="utf-8")


def user_id(conn, username):
    value = conn.execute(
        text("SELECT id FROM users WHERE username = :u"), {"u": username}
    ).scalar()
    if value is None:
        raise unittest.SkipTest(f"数据库里没有 {username}")
    return int(value)


def clean_student(conn, sid: int) -> None:
    for table in ("daily_reminders", "study_records", "user_badges", "focus_sessions"):
        conn.execute(text(f"DELETE FROM {table} WHERE student_id = :sid"), {"sid": sid})
    conn.execute(
        text("DELETE FROM tasks WHERE student_id = :sid AND title LIKE :t"),
        {"sid": sid, "t": "[CHECK]%"},
    )


def seed_seven_days(conn, sid: int) -> None:
    subject_id = int(conn.execute(
        text("SELECT id FROM subjects ORDER BY id LIMIT 1")).scalar())
    task_id = int(conn.execute(
        text("INSERT INTO tasks (student_id, subject_id, title) "
             "VALUES (:sid, :sub, :title)"),
        {"sid": sid, "sub": subject_id, "title": SCAN_TASK_TITLE},
    ).lastrowid)
    for offset in range(6, -1, -1):
        day = TODAY - timedelta(days=offset)
        started = datetime.combine(day, dtime(1, 0))  # UTC 01:00 = 本地 09:00
        ended = started + timedelta(minutes=25)
        session_id = int(conn.execute(
            text("""
                INSERT INTO focus_sessions
                    (student_id, task_id, planned_minutes, started_at, ended_at, status)
                VALUES (:sid, :tid, 25, :started, :ended, 'completed')
            """),
            {"sid": sid, "tid": task_id, "started": started, "ended": ended},
        ).lastrowid)
        conn.execute(
            text("""
                INSERT INTO study_records
                    (focus_session_id, student_id, subject_id,
                     started_at, ended_at, minutes, rating)
                VALUES (:fid, :sid, :sub, :started, :ended, 25, 5)
            """),
            {"fid": session_id, "sid": sid, "sub": subject_id,
             "started": started, "ended": ended},
        )


def badge_count(conn, sid: int) -> int:
    return int(conn.execute(
        text("SELECT COUNT(*) FROM user_badges WHERE student_id = :sid"),
        {"sid": sid},
    ).scalar())


def record_count(conn, sid: int, title: str) -> int:
    return int(conn.execute(
        text("""
            SELECT COUNT(*) FROM study_records
            WHERE student_id = :sid
              AND focus_session_id IN (
                  SELECT id FROM focus_sessions
                  WHERE student_id = :sid
                    AND task_id IN (SELECT id FROM tasks
                                    WHERE student_id = :sid AND title = :title))
        """),
        {"sid": sid, "title": title},
    ).scalar())


class Week4ConcurrencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule_token = os.getenv("SCHEDULE_TOKEN")
        if not cls.schedule_token or len(cls.schedule_token) < 16:
            raise unittest.SkipTest("backend/.env 未配置 SCHEDULE_TOKEN")
        if not os.getenv("CLOUD_DAILY_SCAN_URL"):
            raise unittest.SkipTest("backend/.env 未配置 CLOUD_DAILY_SCAN_URL")
        cls.tokens = {
            name: login(name) for name in (STUDENT_A, STUDENT_B, RATIO_STUDENT)
        }
        with engine.begin() as conn:
            cls.sids = {name: user_id(conn, name) for name in cls.tokens}

    @classmethod
    def tearDownClass(cls):
        set_mode(SCAN_MODE, "ok")
        set_mode(RATIO_MODE, "ok")
        for sid in cls.sids.values():
            with engine.begin() as conn:
                clean_student(conn, sid)

    def setUp(self):
        set_mode(SCAN_MODE, "ok")
        set_mode(RATIO_MODE, "ok")

    # ---- 1. 定时与手工同时触发 ----
    def test_01_timer_and_manual_concurrently_award_once(self):
        sid = self.sids[SCAN_STUDENT]
        with engine.begin() as conn:
            clean_student(conn, sid)
            seed_seven_days(conn, sid)

        results = []

        def fire(trigger):
            results.append(scan({"trigger": trigger}, self.schedule_token))

        threads = [threading.Thread(target=fire, args=(t,)) for t in ("timer", "manual")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(results), 2)
        for status, body in results:
            self.assertEqual(status, 200, body)
        inserted = sum(body["summary"]["inserted"] for _, body in results)
        self.assertEqual(inserted, 1, f"并发触发应只插入 1 条，实际 {inserted}：{results}")
        with engine.begin() as conn:
            self.assertEqual(badge_count(conn, sid), 1, "并发触发后勋章应只有 1 条")

    # ---- 2. 云函数超时降级 ----
    def test_02_scan_cloud_slow_returns_503_without_writing(self):
        sid = self.sids[SCAN_STUDENT]
        with engine.begin() as conn:
            clean_student(conn, sid)
            seed_seven_days(conn, sid)

        set_mode(SCAN_MODE, "slow")  # 替身延迟 6 秒，后端超时 5 秒
        try:
            status, body = scan({"trigger": "manual"}, self.schedule_token)
        finally:
            set_mode(SCAN_MODE, "ok")
        self.assertEqual(status, 503, body)
        self.assertEqual(body.get("detail"), "扫描暂不可用")
        with engine.begin() as conn:
            self.assertEqual(badge_count(conn, sid), 0, "超时不得写入勋章")

    def test_03_ratio_cloud_slow_returns_503(self):
        set_mode(RATIO_MODE, "slow")  # 替身延迟 6 秒，后端超时 3 秒
        try:
            status, body = api("GET", "/api/analytics/subject-ratio",
                               token=self.tokens[RATIO_STUDENT])
        finally:
            set_mode(RATIO_MODE, "ok")
        self.assertEqual(status, 503, body)
        self.assertEqual(body.get("detail"), "统计暂不可用")

    # ---- 3. 两段专注并发结束 ----
    def test_04_two_students_complete_concurrently(self):
        prepared = []
        for name in (STUDENT_A, STUDENT_B):
            token = self.tokens[name]
            status, task = api("POST", "/api/tasks",
                               {"subject_id": 1, "title": DONE_TASK_TITLE}, token)
            self.assertEqual(status, 201, task)
            status, session = api("POST", "/api/focus/start",
                                  {"task_id": task["id"], "planned_minutes": 1,
                                   "rest_minutes": 5}, token)
            self.assertEqual(status, 201, session)
            prepared.append((name, session["session_id"], token))

        # 服务端要求至少过一个计划分钟，两个会话一起等一次即可
        time.sleep(65)

        results = []

        def complete(name, session_id, token):
            results.append((name, api(
                "POST", f"/api/focus/{session_id}/complete", {"rating": 4}, token)))

        threads = [
            threading.Thread(target=complete, args=item) for item in prepared
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(results), 2)
        for name, (status, body) in results:
            self.assertEqual(status, 200, f"{name} 并发结束失败：{body}")

        with engine.begin() as conn:
            for name in (STUDENT_A, STUDENT_B):
                sid = self.sids[name]
                self.assertEqual(
                    record_count(conn, sid, DONE_TASK_TITLE), 1,
                    f"{name} 应恰好写入 1 条学习记录",
                )

    # ---- 4. 自定义模式不休息（rest_minutes=0）----
    def test_06_rest_minutes_zero_allowed(self):
        token = self.tokens[STUDENT_A]
        status, task = api("POST", "/api/tasks",
                           {"subject_id": 1, "title": DONE_TASK_TITLE}, token)
        self.assertEqual(status, 201, task)
        status, session = api("POST", "/api/focus/start",
                              {"task_id": task["id"], "planned_minutes": 1,
                               "rest_minutes": 0}, token)
        self.assertEqual(status, 201, session)
        self.assertEqual(session.get("rest_minutes"), 0,
                         "自定义模式应允许不设休息（rest_minutes=0）")
        api("POST", f"/api/focus/{session['session_id']}/abandon", None, token)

    # ---- 6. 测试模式：10 秒完成，按计划分钟数记账 ----
    def test_07_test_mode_completes_in_ten_seconds(self):
        token = self.tokens[STUDENT_A]
        status, task = api("POST", "/api/tasks",
                           {"subject_id": 1, "title": DONE_TASK_TITLE}, token)
        self.assertEqual(status, 201, task)
        status, session = api("POST", "/api/focus/start",
                              {"task_id": task["id"], "planned_minutes": 25,
                               "rest_minutes": 5, "test_mode": True}, token)
        self.assertEqual(status, 201, session)
        self.assertTrue(session.get("is_test"), "测试模式标记应回传")

        with engine.begin() as conn:
            conn.execute(
                text("UPDATE focus_sessions SET started_at = "
                     "DATE_SUB(UTC_TIMESTAMP(), INTERVAL 11 SECOND) WHERE id = :sid"),
                {"sid": session["session_id"]},
            )

        status, body = api("POST", f"/api/focus/{session['session_id']}/complete",
                           {"rating": 5}, token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["minutes"], 25,
                         "测试模式按计划分钟数记账（演示 25 分钟效果）")

        with engine.begin() as conn:
            conn.execute(text("DELETE FROM study_records WHERE focus_session_id = :s"),
                         {"s": session["session_id"]})
            conn.execute(text("DELETE FROM focus_sessions WHERE id = :s"),
                         {"s": session["session_id"]})

    # ---- 5. 同一学生第二个活跃会话被拒 ----
    def test_05_second_active_session_is_rejected(self):
        token = self.tokens[STUDENT_A]
        status, task = api("POST", "/api/tasks",
                           {"subject_id": 1, "title": DONE_TASK_TITLE}, token)
        self.assertEqual(status, 201, task)
        status, session = api("POST", "/api/focus/start",
                              {"task_id": task["id"], "planned_minutes": 1,
                               "rest_minutes": 5}, token)
        self.assertEqual(status, 201, session)

        status, body = api("POST", "/api/focus/start",
                           {"task_id": task["id"], "planned_minutes": 1,
                            "rest_minutes": 5}, token)
        self.assertEqual(status, 409, body)
        self.assertIn("active session", body.get("detail", "").lower())
        # 收尾：放弃这个会话，避免遗留活跃状态影响其他用例
        api("POST", f"/api/focus/{session['session_id']}/abandon", None, token)


if __name__ == "__main__":
    unittest.main()

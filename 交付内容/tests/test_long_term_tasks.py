"""长期任务（recurring）接口测试：创建、列表计数、可反复使用。

前置：MySQL 与 FastAPI 运行，demo 账号可登录。

运行：set DEMO_PASSWORD=<演示密码>；python -m unittest tests.test_long_term_tasks -v
"""

import json
import os
import sys
import unittest
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import bindparam, text  # noqa: E402

from app.database import engine  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
STUDENT = os.getenv("LONG_TASK_STUDENT", "demo6_s01")
LONG_TITLE = "[CHECK] 长期任务 每日英语单词"
ONCE_TITLE = "[CHECK] 一次性任务 周测复习"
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
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


class LongTermTaskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise unittest.SkipTest("未设置 DEMO_PASSWORD 环境变量")
        status, body = api("POST", "/api/auth/login",
                           {"username": STUDENT, "password": password})
        if status != 200:
            raise unittest.SkipTest(f"{STUDENT} 登录失败：{body}")
        cls.token = body["access_token"]
        with engine.begin() as conn:
            cls.sid = int(conn.execute(
                text("SELECT id FROM users WHERE username = :u"), {"u": STUDENT}
            ).scalar())
            cls.subject_id = int(conn.execute(
                text("SELECT id FROM subjects ORDER BY id LIMIT 1")).scalar())
            cls.clean(conn)

    @classmethod
    def tearDownClass(cls):
        with engine.begin() as conn:
            cls.clean(conn)

    @classmethod
    def clean(cls, conn):
        cls.clean_by_title(conn, LONG_TITLE)
        cls.clean_by_title(conn, ONCE_TITLE)

    @staticmethod
    def clean_by_title(conn, title):
        task_ids = conn.execute(
            text("SELECT id FROM tasks WHERE title = :t"), {"t": title}
        ).scalars().all()
        if task_ids:
            session_ids = conn.execute(
                text("SELECT id FROM focus_sessions WHERE task_id IN :ids")
                .bindparams(bindparam("ids", expanding=True)),
                {"ids": task_ids},
            ).scalars().all()
            if session_ids:
                conn.execute(
                    text("DELETE FROM study_records WHERE focus_session_id IN :ids")
                    .bindparams(bindparam("ids", expanding=True)),
                    {"ids": session_ids},
                )
                conn.execute(
                    text("DELETE FROM focus_sessions WHERE id IN :ids")
                    .bindparams(bindparam("ids", expanding=True)),
                    {"ids": session_ids},
                )
        conn.execute(text("DELETE FROM tasks WHERE title = :t"), {"t": title})

    def create(self, title, recurring):
        status, body = api("POST", "/api/tasks",
                           {"subject_id": self.subject_id, "title": title,
                            "recurring": recurring}, self.token)
        self.assertEqual(status, 201, body)
        return body

    def insert_record(self, task_id):
        """直接造一条已完成的专注记录，等价于学生完成了一次专注。"""
        with engine.begin() as conn:
            started = datetime.now(UTC_PLUS_8) - timedelta(hours=2)
            started_utc = started.astimezone(timezone.utc).replace(tzinfo=None)
            ended_utc = started_utc + timedelta(minutes=25)
            session_id = int(conn.execute(
                text("""
                    INSERT INTO focus_sessions
                        (student_id, task_id, planned_minutes, rest_minutes,
                         started_at, ended_at, status)
                    VALUES (:sid, :tid, 25, 5, :started, :ended, 'completed')
                """),
                {"sid": self.sid, "tid": task_id,
                 "started": started_utc, "ended": ended_utc},
            ).lastrowid)
            conn.execute(
                text("""
                    INSERT INTO study_records
                        (focus_session_id, student_id, subject_id,
                         started_at, ended_at, minutes, rating)
                    VALUES (:fid, :sid, :subject, :started, :ended, 25, 4)
                """),
                {"fid": session_id, "sid": self.sid,
                 "subject": self.subject_id,
                 "started": started_utc, "ended": ended_utc},
            )

    def test_long_term_task_is_reusable(self):
        task = self.create(LONG_TITLE, True)
        self.assertTrue(task["recurring"])
        self.assertEqual(task["focus_count"], 0)

        # 连续两次「完成专注」后，长期任务仍然存在、计数累加
        self.insert_record(task["id"])
        self.insert_record(task["id"])

        status, tasks = api("GET", "/api/tasks", token=self.token)
        self.assertEqual(status, 200, tasks)
        found = next(item for item in tasks if item["id"] == task["id"])
        self.assertTrue(found["recurring"])
        self.assertEqual(found["focus_count"], 2,
                         "长期任务应累计专注次数，可反复使用")

        # 长期任务不会被「标记完成」按钮隐藏：接口仍允许状态更新，但前端不展示该按钮
        status, updated = api("PATCH", f"/api/tasks/{task['id']}",
                              {"status": "in_progress"}, self.token)
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["status"], "in_progress")

    def test_one_time_task_defaults_to_non_recurring(self):
        task = self.create(ONCE_TITLE, False)
        self.assertFalse(task["recurring"])
        self.assertEqual(task["focus_count"], 0)


if __name__ == "__main__":
    unittest.main()

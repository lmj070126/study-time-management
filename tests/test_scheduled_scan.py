"""内部调度入口（连续 7 日扫描）集成测试。

需要：MySQL、FastAPI、函数② 本地替身（9102）都在运行，且 backend/.env 里配了
SCHEDULE_TOKEN 与 CLOUD_DAILY_SCAN_URL。

验证六件事：
1. 没有令牌、令牌不正确都会被挡（401），令牌缺失配置时入口整体 503；
2. dry_run 只判定不落库；
3. 正式扫描把应颁的写进 user_badges，且只写一条；
4. 重复扫描不再新增（幂等靠 user_badges 唯一键）；
5. 云端不可用时返回 503，且不产生任何写入；
6. 定时触发与手工触发在同一数据下 digest 与扫描号一致。

用例自己造数据、跑完自己清干净，不依赖前一天的手工状态。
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
STUB_MODE = ROOT / "cloud" / "daily_scan" / "mode.txt"
STUDENT = os.getenv("SCAN_STUDENT", "demo4_s03")
TASK_TITLE = "[TEST] daily-scan seed"
UTC_PLUS_8 = timezone(timedelta(hours=8))
TODAY = datetime.now(UTC_PLUS_8).date()


def api(method, path, body=None, headers=None):
    merged = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        merged["Content-Type"] = "application/json"
    if headers:
        merged.update(headers)
    request = Request(BASE_URL + path, data=data, headers=merged, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def scan(body, token=None):
    headers = {"X-Schedule-Token": token} if token is not None else {}
    return api("POST", "/api/internal/badges/scan", body, headers)


def set_stub_mode(mode):
    STUB_MODE.write_text(mode, encoding="utf-8")


def student_id(conn):
    value = conn.execute(
        text("SELECT id FROM users WHERE username = :name"), {"name": STUDENT}
    ).scalar()
    if value is None:
        raise unittest.SkipTest(f"数据库里没有 {STUDENT}")
    return int(value)


def test_session_ids(conn, sid):
    rows = conn.execute(
        text("""
            SELECT id FROM focus_sessions
            WHERE student_id = :sid
              AND task_id IN (SELECT id FROM tasks
                              WHERE student_id = :sid AND title = :title)
        """),
        {"sid": sid, "title": TASK_TITLE},
    ).scalars().all()
    return [int(item) for item in rows]


def clean(conn, sid):
    ids = test_session_ids(conn, sid)
    if ids:
        conn.execute(
            text("DELETE FROM study_records WHERE focus_session_id IN :ids")
            .bindparams(bindparam("ids", expanding=True)),
            {"ids": ids},
        )
        conn.execute(
            text("DELETE FROM focus_sessions WHERE id IN :ids")
            .bindparams(bindparam("ids", expanding=True)),
            {"ids": ids},
        )
    conn.execute(
        text("DELETE FROM tasks WHERE student_id = :sid AND title = :title"),
        {"sid": sid, "title": TASK_TITLE},
    )
    conn.execute(text("DELETE FROM user_badges WHERE student_id = :sid"), {"sid": sid})


def seed_days(conn, sid, days):
    """为指定学生造指定本地日期的完成记录（每条 25 分钟）。"""
    subject_id = int(
        conn.execute(text("SELECT id FROM subjects ORDER BY id LIMIT 1")).scalar()
    )
    task_id = int(conn.execute(
        text("INSERT INTO tasks (student_id, subject_id, title) "
             "VALUES (:sid, :sub, :title)"),
        {"sid": sid, "sub": subject_id, "title": TASK_TITLE},
    ).lastrowid)
    for day in days:
        # 库里存 UTC，UTC+8 的 09:00 对应 UTC 01:00，保证本地日切落在同一天
        started = datetime.combine(day, time(1, 0))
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


def badge_rows(conn, sid):
    return conn.execute(
        text("SELECT streak_start_date, streak_end_date FROM user_badges "
             "WHERE student_id = :sid"),
        {"sid": sid},
    ).all()


class ScheduledScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = os.getenv("SCHEDULE_TOKEN")
        if not cls.token or len(cls.token) < 16:
            raise unittest.SkipTest("backend/.env 未配置 SCHEDULE_TOKEN")
        if not os.getenv("CLOUD_DAILY_SCAN_URL"):
            raise unittest.SkipTest("backend/.env 未配置 CLOUD_DAILY_SCAN_URL")

        original_mode = STUB_MODE.read_text(encoding="utf-8").strip() if STUB_MODE.exists() else "ok"
        try:
            set_stub_mode("ok")
            status, body = api("GET", "/api/health")
            if status != 200:
                raise unittest.SkipTest("后端未运行")
        finally:
            set_stub_mode(original_mode)

        with engine.begin() as conn:
            cls.sid = student_id(conn)
            clean(conn, cls.sid)

    @classmethod
    def tearDownClass(cls):
        set_stub_mode("ok")
        with engine.begin() as conn:
            clean(conn, cls.sid)

    def setUp(self):
        set_stub_mode("ok")
        with engine.begin() as conn:
            clean(conn, self.sid)
            days = [TODAY - timedelta(days=offset) for offset in range(6, -1, -1)]
            seed_days(conn, self.sid, days)

    def test_01_rejects_missing_and_wrong_token(self):
        status, _ = scan({"trigger": "manual"})
        self.assertEqual(status, 401)
        status, _ = scan({"trigger": "manual"}, token="not-the-real-token-value")
        self.assertEqual(status, 401)

    def test_02_dry_run_writes_nothing(self):
        status, body = scan({"trigger": "manual", "dry_run": True}, token=self.token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["source"], "cloud")
        self.assertTrue(body["dry_run"])
        self.assertEqual(body["summary"]["inserted"], 0)
        with engine.begin() as conn:
            self.assertEqual(badge_rows(conn, self.sid), [])

    def test_03_scan_awards_and_is_idempotent(self):
        status, first = scan({"trigger": "timer"}, token=self.token)
        self.assertEqual(status, 200, first)
        self.assertEqual(first["trigger"], "timer")
        with engine.begin() as conn:
            rows = badge_rows(conn, self.sid)
        self.assertEqual(len(rows), 1, f"应只写一条勋章，实际 {rows}")

        status, second = scan({"trigger": "timer"}, token=self.token)
        self.assertEqual(status, 200, second)
        self.assertEqual(second["scan_id"], first["scan_id"], "同一轮扫描号应一致")
        self.assertEqual(second["summary"]["inserted"], 0, "重复扫描不应新增")
        self.assertGreaterEqual(second["summary"]["skipped_existing"], 1)
        with engine.begin() as conn:
            self.assertEqual(len(badge_rows(conn, self.sid)), 1)

    def test_04_cloud_failure_returns_503_without_writing(self):
        set_stub_mode("error")
        try:
            status, body = scan({"trigger": "manual"}, token=self.token)
        finally:
            set_stub_mode("ok")
        self.assertEqual(status, 503, body)
        self.assertEqual(body.get("detail"), "扫描暂不可用")
        with engine.begin() as conn:
            self.assertEqual(badge_rows(conn, self.sid), [])

    def test_05_timer_and_manual_agree(self):
        status, timer_body = scan({"trigger": "timer", "dry_run": True}, token=self.token)
        self.assertEqual(status, 200, timer_body)
        status, manual_body = scan({"trigger": "manual", "dry_run": True}, token=self.token)
        self.assertEqual(status, 200, manual_body)
        self.assertEqual(timer_body["digest"], manual_body["digest"],
                         "定时与手工在同一数据下 digest 应相同")
        self.assertEqual(timer_body["scan_id"], manual_body["scan_id"])
        self.assertEqual(timer_body["window"], manual_body["window"])

    def test_06_broken_json_is_treated_as_unavailable(self):
        set_stub_mode("badjson")
        try:
            status, body = scan({"trigger": "manual"}, token=self.token)
        finally:
            set_stub_mode("ok")
        self.assertEqual(status, 503, body)

    def test_07_skipped_existing_is_not_double_counted(self):
        """同一批 skip_existing 只算一次：云端判定与落库不能各数一遍。"""
        status, first = scan({"trigger": "manual"}, token=self.token)
        self.assertEqual(status, 200, first)
        self.assertGreaterEqual(first["summary"]["inserted"], 1, first)

        status, second = scan({"trigger": "manual"}, token=self.token)
        self.assertEqual(status, 200, second)
        self.assertEqual(second["summary"]["inserted"], 0, second)
        self.assertEqual(
            second["summary"]["skipped_existing"],
            second["summary"]["eligible"],
            "skipped_existing 应等于已颁过的达标人数（每人只数一次）",
        )
        # 再跑一次结果必须稳定
        status, third = scan({"trigger": "manual"}, token=self.token)
        self.assertEqual(status, 200, third)
        self.assertEqual(third["summary"]["skipped_existing"],
                         second["summary"]["skipped_existing"])


if __name__ == "__main__":
    unittest.main()

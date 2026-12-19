"""第 3 周补修验证：连续天数的日期边界、可改门槛、华为云定时 → 真实数据 → 颁奖链路。

对应评审提出的两件事：
  第 3 周 T3.1 / T3.4：修复 7 天连续学习的日期边界和可修改勋章门槛
      —— 跨日、断签、不同门槛均计算正确；
  第 3 周 T3.1：打通华为云每日定时颁奖完整链路
      —— 自动触发真实数据扫描，符合条件只颁一次。

分两层：
  纯函数层（不需要任何服务，直接跑）
  集成层（需要 MySQL、FastAPI、9102 替身都在运行；缺条件自动跳过）
"""

import json
import os
import sys
import unittest
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import bindparam, text  # noqa: E402

from app.analytics_metrics import badge_decision  # noqa: E402
from app.analytics_metrics import current_streak as backend_streak  # noqa: E402
from app.database import engine  # noqa: E402

import importlib.util  # noqa: E402

# 按路径加载云函数②，避免和 cloud/subject_ratio/index.py 的模块名 index 撞车
_spec = importlib.util.spec_from_file_location(
    "week3_daily_scan_index", ROOT / "cloud" / "daily_scan" / "index.py"
)
cloud_index = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cloud_index)

BASE_URL = "http://127.0.0.1:8000"
UTC_PLUS_8 = timezone(timedelta(hours=8))
TODAY = datetime.now(UTC_PLUS_8).date()
STUDENT = os.getenv("SCAN_STUDENT_W3", "demo4_s04")
TASK_TITLE = "[TEST] week3 date-boundary seed"


def days_ending(as_of: date, count: int) -> set:
    return {as_of - timedelta(days=offset) for offset in range(count)}


# --------------------------------------------------------------------------
# 纯函数层
# --------------------------------------------------------------------------
class DateBoundaryUnitTest(unittest.TestCase):
    def test_backend_grace_today_missing(self):
        """今天还没结束：今天暂无记录不算断签，从昨天往回数。"""
        dates = days_ending(TODAY, 8) - {TODAY}
        length, start = backend_streak(dates, TODAY)
        self.assertEqual((length, start), (7, TODAY - timedelta(days=7)))

    def test_backend_two_days_missing_is_a_break(self):
        dates = {TODAY - timedelta(days=n) for n in (2, 3, 4, 5, 6, 7, 8)}
        self.assertEqual(backend_streak(dates, TODAY), (0, None))

    def test_backend_cross_day_counts_on_local_day(self):
        """跨日：同一段连续跨越月份/年份，仍按 UTC+8 本地日期连续计数。"""
        dates = {date(2026, 12, 29), date(2026, 12, 30), date(2026, 12, 31),
                 date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3),
                 date(2027, 1, 4)}
        self.assertEqual(backend_streak(dates, date(2027, 1, 4)),
                         (7, date(2026, 12, 29)))

    def test_cloud_streak_not_capped_at_seven(self):
        records = [d.isoformat() for d in sorted(days_ending(TODAY, 12))]
        length, start = cloud_index.current_streak(records, TODAY)
        self.assertEqual(length, 12, "连续超过 7 天不能被窗口截断")
        self.assertEqual(start, TODAY - timedelta(days=11))

    def test_cloud_grace_and_break(self):
        records = [d.isoformat() for d in sorted(days_ending(TODAY, 8) - {TODAY})]
        self.assertEqual(cloud_index.current_streak(records, TODAY),
                         (7, TODAY - timedelta(days=7)))
        broken = [d.isoformat() for d in
                  sorted({TODAY - timedelta(days=n) for n in (2, 3, 4, 5, 6, 7, 8)})]
        self.assertEqual(cloud_index.current_streak(broken, TODAY), (0, None))

    def test_threshold_above_seven_is_awardable(self):
        records = [{"student_key": "s01",
                    "recorded_dates": [d.isoformat() for d in sorted(days_ending(TODAY, 10))]}]
        decision = cloud_index.decide(records, {}, TODAY, required_days=10)[0]
        self.assertTrue(decision["eligible"])
        self.assertEqual(decision["action"], "award")
        self.assertEqual(decision["streak_days"], 10)

    def test_extending_streak_keeps_start_and_skips(self):
        """连续从 7 天延长到 9 天：起点不变，同一轮不再颁第二次。"""
        records = [{"student_key": "s01",
                    "recorded_dates": [d.isoformat() for d in sorted(days_ending(TODAY, 9))]}]
        first = cloud_index.decide(records, {}, TODAY, required_days=7)[0]
        awarded = {"s01": [first["streak_start_date"]]}
        second = cloud_index.decide(records, awarded, TODAY, required_days=7)[0]
        self.assertEqual(second["streak_start_date"], first["streak_start_date"])
        self.assertEqual(second["action"], "skip_existing")
        self.assertFalse(badge_decision(
            recorded_dates=days_ending(TODAY, 9),
            today_local=TODAY,
            awarded_start_dates=[first["streak_start_date"]],
            required_days=7,
        )["should_insert"])


# --------------------------------------------------------------------------
# 集成层
# --------------------------------------------------------------------------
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


def load_env_token() -> str | None:
    token = os.getenv("SCHEDULE_TOKEN")
    if token:
        return token
    env_file = ROOT / "backend" / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("SCHEDULE_TOKEN="):
            return line.strip().split("=", 1)[1].strip().strip('"').strip("'")
    return None


def scan(body: dict, token: str | None):
    headers = {"X-Schedule-Token": token} if token else {}
    return api("POST", "/api/internal/badges/scan", body, headers)


def student_id(conn) -> int:
    value = conn.execute(
        text("SELECT id FROM users WHERE username = :name"), {"name": STUDENT}
    ).scalar()
    if value is None:
        raise unittest.SkipTest(f"数据库里没有 {STUDENT}")
    return int(value)


def session_ids(conn, sid: int):
    return [int(item) for item in conn.execute(
        text("""
            SELECT id FROM focus_sessions
            WHERE student_id = :sid
              AND task_id IN (SELECT id FROM tasks
                              WHERE student_id = :sid AND title = :title)
        """),
        {"sid": sid, "title": TASK_TITLE},
    ).scalars().all()]


def clean(conn, sid: int):
    ids = session_ids(conn, sid)
    if ids:
        conn.execute(
            text("DELETE FROM study_records WHERE focus_session_id IN :ids")
            .bindparams(bindparam("ids", expanding=True)), {"ids": ids})
        conn.execute(
            text("DELETE FROM focus_sessions WHERE id IN :ids")
            .bindparams(bindparam("ids", expanding=True)), {"ids": ids})
    conn.execute(text("DELETE FROM tasks WHERE student_id = :sid AND title = :title"),
                 {"sid": sid, "title": TASK_TITLE})
    conn.execute(text("DELETE FROM user_badges WHERE student_id = :sid"), {"sid": sid})


def seed_days(conn, sid: int, days):
    subject_id = int(conn.execute(
        text("SELECT id FROM subjects ORDER BY id LIMIT 1")).scalar())
    task_id = int(conn.execute(
        text("INSERT INTO tasks (student_id, subject_id, title) "
             "VALUES (:sid, :sub, :title)"),
        {"sid": sid, "sub": subject_id, "title": TASK_TITLE},
    ).lastrowid)
    for day in days:
        started = datetime.combine(day, time(1, 0))  # UTC 01:00 = 本地 09:00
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


def badge_rows(conn, sid: int):
    return conn.execute(
        text("""
            SELECT ub.streak_start_date, ub.streak_end_date, r.id AS rule_id
            FROM user_badges ub JOIN badge_rules r ON r.id = ub.badge_rule_id
            WHERE ub.student_id = :sid
        """),
        {"sid": sid},
    ).mappings().all()


class DateBoundaryIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = load_env_token()
        if not cls.token or len(cls.token) < 16:
            raise unittest.SkipTest("backend/.env 未配置 SCHEDULE_TOKEN")
        try:
            status, _ = api("GET", "/api/health")
        except Exception:
            raise unittest.SkipTest("后端未运行")
        if status != 200:
            raise unittest.SkipTest("后端未运行")
        with engine.begin() as conn:
            cls.sid = student_id(conn)
            clean(conn, cls.sid)
            cls.rule_id = int(conn.execute(
                text("SELECT id FROM badge_rules WHERE badge_code = 'streak_7d'")
            ).scalar())

    @classmethod
    def tearDownClass(cls):
        with engine.begin() as conn:
            clean(conn, cls.sid)
            conn.execute(text(
                "UPDATE badge_rules SET required_days = 7, enabled = TRUE "
                "WHERE badge_code = 'streak_7d'"))

    def setUp(self):
        with engine.begin() as conn:
            clean(conn, self.sid)
            seed_days(conn, self.sid, sorted(days_ending(TODAY, 10)))

    def _badge_count(self) -> int:
        with engine.begin() as conn:
            return len(badge_rows(conn, self.sid))

    def test_01_long_streak_awards_once_with_stable_start(self):
        """10 天连续：发放一次，起点是真正的第一天；次日再扫不再新增。"""
        status, first = scan({"trigger": "timer", "as_of": TODAY.isoformat()}, self.token)
        self.assertEqual(status, 200, first)
        self.assertGreaterEqual(first["summary"]["inserted"], 1, first)
        with engine.begin() as conn:
            rows = badge_rows(conn, self.sid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["streak_start_date"], TODAY - timedelta(days=9))

        # 第二天（今天仍无记录）：从昨天往回数，还是同一段连续，起点不变 → 跳过
        tomorrow = TODAY + timedelta(days=1)
        status, second = scan({"trigger": "timer", "as_of": tomorrow.isoformat()}, self.token)
        self.assertEqual(status, 200, second)
        self.assertEqual(second["summary"]["inserted"], 0, second)
        self.assertGreaterEqual(second["summary"]["skipped_existing"], 1)
        self.assertEqual(self._badge_count(), 1)

    def test_02_threshold_above_seven(self):
        """管理员把门槛调到 10 天，10 天连续应能达标。"""
        with engine.begin() as conn:
            conn.execute(text("UPDATE badge_rules SET required_days = 10 WHERE id = :rid"),
                         {"rid": self.rule_id})
        try:
            status, body = scan({"trigger": "manual", "as_of": TODAY.isoformat()}, self.token)
            self.assertEqual(status, 200, body)
            self.assertEqual(body["required_days"], 10)
            self.assertEqual(body["summary"]["inserted"], 1, body)
            self.assertEqual(body["window"]["days"], 10)
            with engine.begin() as conn:
                rows = badge_rows(conn, self.sid)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["streak_start_date"], TODAY - timedelta(days=9))
        finally:
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE badge_rules SET required_days = 7 WHERE id = :rid"),
                    {"rid": self.rule_id})

    def test_03_cloud_timer_callback_awards_real_data(self):
        """定时器原始事件 → 云函数回调后端 → 真实数据扫描 → 落库，只颁一次。"""
        # 7 天连续即可达标（改成 7 天门槛的 10 天数据同样达标）
        old_url = os.environ.get("CALLBACK_URL")
        old_token = os.environ.get("SCHEDULE_TOKEN")
        os.environ["CALLBACK_URL"] = BASE_URL + "/api/internal/badges/scan"
        os.environ["SCHEDULE_TOKEN"] = self.token
        try:
            event = {
                "version": "v2.0",
                "time": datetime.combine(TODAY, time(1, 0), tzinfo=UTC_PLUS_8).isoformat(),
                "trigger_type": "TIMER",
                "trigger_name": "daily-scan-0100",
                "user_event": "{\"task\": \"streak_scan\", \"source\": \"timer\"}",
            }
            first = cloud_index.handler(event, None)
            self.assertEqual(first["dispatch"]["status"], "ok", first["dispatch"])
            self.assertEqual(first["dispatch"]["http_status"], 200)
            self.assertEqual(self._badge_count(), 1, "定时链路应落库 1 条勋章")

            second = cloud_index.handler(event, None)
            self.assertEqual(second["dispatch"]["status"], "ok", second["dispatch"])
            self.assertEqual(self._badge_count(), 1, "重复触发不得新增")
            self.assertEqual(second["dispatch"]["result"]["inserted"], 0)
        finally:
            if old_url is None:
                os.environ.pop("CALLBACK_URL", None)
            else:
                os.environ["CALLBACK_URL"] = old_url
            if old_token is None:
                os.environ.pop("SCHEDULE_TOKEN", None)
            else:
                os.environ["SCHEDULE_TOKEN"] = old_token


if __name__ == "__main__":
    unittest.main()

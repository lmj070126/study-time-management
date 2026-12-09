"""班主任端接口测试（T3.3）。

需要 MySQL 与 FastAPI 运行、demo 账号可登录。

验证：
1. 班级清单按角色过滤：班主任只看到自己带的班，管理员看到全部，学生 403；
2. 匿名榜只有 rank / alias / minutes 三个字段，没有 id、用户名、科目拆分；
3. 匿名榜改参数也拿不到更多信息（limit 只能在 1–20 之间）；
4. 4 人班的匿名榜同样整段静默；
5. 班主任跨班看榜 403；
6. 班主任调用学生侧接口（统计、周报、勋章、开始专注）一律 403，且不产生写入。
"""

import json
import os
import sys
import unittest
from getpass import getpass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
BIG_CLASS = os.getenv("BIG_CLASS_NAME", "DEMO-Class-6")
SMALL_CLASS = os.getenv("SMALL_CLASS_NAME", "DEMO-Class-4")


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


def login(username, password):
    status, body = api("POST", "/api/auth/login",
                       {"username": username, "password": password})
    return body.get("access_token") if status == 200 else None


def find_class_id(name):
    with engine.begin() as conn:
        return conn.execute(
            text("SELECT id FROM classes WHERE class_name = :name"), {"name": name}
        ).scalar()


class TeacherConsoleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        cls.tokens = {
            "teacher6": login("demo_teacher6", password),
            "teacher4": login("demo_teacher4", password),
            "student": login("demo6_s01", password),
            "admin": login("demo_admin", password),
        }
        missing = [name for name, token in cls.tokens.items() if not token]
        if missing:
            raise unittest.SkipTest(f"这些账号登录失败：{missing}")
        cls.big_id = find_class_id(BIG_CLASS)
        cls.small_id = find_class_id(SMALL_CLASS)
        if not (cls.big_id and cls.small_id):
            raise unittest.SkipTest("数据库里缺少演示班级")

    def token(self, name):
        return self.tokens[name]

    # ---- 1. 班级清单 ----
    def test_01_class_list_is_scoped_by_role(self):
        status, body = api("GET", "/api/classes", token=self.token("teacher6"))
        self.assertEqual(status, 200, body)
        self.assertEqual([item["class_name"] for item in body["classes"]], [BIG_CLASS])
        self.assertEqual(body["classes"][0]["student_count"], 6)
        self.assertTrue(body["classes"][0]["sufficient"])
        self.assertEqual(body["threshold"], 5)

        status, body = api("GET", "/api/classes", token=self.token("teacher4"))
        self.assertEqual(status, 200, body)
        self.assertEqual([item["class_name"] for item in body["classes"]], [SMALL_CLASS])
        self.assertFalse(body["classes"][0]["sufficient"])

        status, body = api("GET", "/api/classes", token=self.token("admin"))
        self.assertEqual(status, 200, body)
        self.assertEqual(len(body["classes"]), 2)

        status, _ = api("GET", "/api/classes", token=self.token("student"))
        self.assertEqual(status, 403)

    # ---- 2. 匿名榜字段 ----
    def test_02_leaderboard_only_alias_and_minutes(self):
        status, body = api("GET", f"/api/classes/{self.big_id}/leaderboard",
                           token=self.token("teacher6"))
        self.assertEqual(status, 200, body)
        self.assertFalse(body["suppressed"])
        self.assertTrue(body["privacy"]["anonymized"])
        self.assertTrue(body["entries"], "6 人班本周应有上榜记录")
        for entry in body["entries"]:
            self.assertEqual(set(entry), {"rank", "alias", "minutes"})
            self.assertRegex(entry["alias"], r"^学生#\d{4}$",
                             "匿名榜编号应为 学生#四位数字，如 学生#1064")
            self.assertNotIn("demo6_alias", entry["alias"])
        ranks = [entry["rank"] for entry in body["entries"]]
        self.assertEqual(ranks, list(range(1, len(ranks) + 1)))
        minutes = [entry["minutes"] for entry in body["entries"]]
        self.assertEqual(minutes, sorted(minutes, reverse=True), "应按分钟降序")

        # 编号稳定：同一学生两次请求应得到同一个编号
        aliases = [entry["alias"] for entry in body["entries"]]
        _, again = api("GET", f"/api/classes/{self.big_id}/leaderboard",
                       token=self.token("teacher6"))
        self.assertEqual([e["alias"] for e in again["entries"]], aliases,
                         "同一学生的匿名编号应在多次请求间保持稳定")
        # 班内唯一
        self.assertEqual(len(aliases), len(set(aliases)), "班内匿名编号不应重复")

        # 编号不是 users.alias，不能从榜单反推真实化名
        with engine.begin() as conn:
            real_aliases = set(conn.execute(
                text("SELECT alias FROM users WHERE class_id = :cid AND role = 'student'"),
                {"cid": self.big_id},
            ).scalars().all())
        self.assertFalse(real_aliases & set(aliases),
                         "榜单编号不得等于 users.alias")

        # 榜单里不能出现学生用户名或学号
        text_body = json.dumps(body, ensure_ascii=False)
        self.assertNotIn("demo6_s0", text_body)
        self.assertNotIn("student_id", text_body)

    # ---- 3. 参数无法展开 ----
    def test_03_leaderboard_parameters_cannot_expand(self):
        _, plain = api("GET", f"/api/classes/{self.big_id}/leaderboard",
                       token=self.token("teacher6"))
        status, limited = api(
            "GET",
            f"/api/classes/{self.big_id}/leaderboard?limit=2&include_details=true"
            "&student_id=1&sort=alias",
            token=self.token("teacher6"),
        )
        self.assertEqual(status, 200, limited)
        self.assertEqual(len(limited["entries"]), 2)
        self.assertEqual(limited["entries"], plain["entries"][:2])
        status, _ = api("GET", f"/api/classes/{self.big_id}/leaderboard?limit=99",
                        token=self.token("teacher6"))
        self.assertEqual(status, 422, "limit 超出 1–20 应被拒")

    # ---- 4. 4 人班静默 ----
    def test_04_small_class_leaderboard_is_suppressed(self):
        status, body = api("GET", f"/api/classes/{self.small_id}/leaderboard",
                           token=self.token("teacher4"))
        self.assertEqual(status, 200, body)
        self.assertTrue(body["suppressed"])
        self.assertEqual(body["message"], "人数不足，暂不展示")
        self.assertEqual(body["entries"], [])
        self.assertEqual(body["privacy"]["student_count"], 4)

    # ---- 5. 跨班 ----
    def test_05_teacher_cannot_read_other_class_leaderboard(self):
        status, _ = api("GET", f"/api/classes/{self.small_id}/leaderboard",
                        token=self.token("teacher6"))
        self.assertEqual(status, 403)

    def test_06_student_cannot_read_any_leaderboard(self):
        status, _ = api("GET", f"/api/classes/{self.big_id}/leaderboard",
                        token=self.token("student"))
        self.assertEqual(status, 403)

    # ---- 6. 班主任不能碰学生侧接口 ----
    def test_07_teacher_blocked_from_student_endpoints(self):
        cases = [
            ("GET", "/api/analytics/overview"),
            ("GET", "/api/analytics/weekly-report"),
            ("GET", "/api/analytics/subject-ratio"),
            ("GET", "/api/badges"),
            ("POST", "/api/badges/evaluate"),
            ("GET", "/api/focus"),
            ("GET", "/api/focus/records"),
            ("GET", "/api/reminders/today"),
            ("GET", "/api/tasks"),
        ]
        for method, path in cases:
            status, body = api(method, path, {} if method == "POST" else None,
                               token=self.token("teacher6"))
            self.assertEqual(status, 403, f"{method} {path} 应 403，实际 {status} {body}")

    def test_08_teacher_cannot_write_any_study_time(self):
        with engine.begin() as conn:
            before = conn.execute(
                text("SELECT COUNT(*) FROM study_records")
            ).scalar()

        status, body = api("POST", "/api/focus/start",
                           {"task_id": 1, "planned_minutes": 25},
                           token=self.token("teacher6"))
        self.assertEqual(status, 403, body)

        with engine.begin() as conn:
            after = conn.execute(
                text("SELECT COUNT(*) FROM study_records")
            ).scalar()
        self.assertEqual(before, after, "被拒的请求不得产生任何记录")

    def test_09_admin_sees_but_has_no_class_drilldown(self):
        status, body = api("GET", f"/api/classes/{self.big_id}/leaderboard",
                           token=self.token("admin"))
        self.assertEqual(status, 200, body)
        for entry in body["entries"]:
            self.assertEqual(set(entry), {"rank", "alias", "minutes"})

    # ---- 10. 班级学生名单（与匿名榜不冲突）----
    def test_10_class_roster_has_no_study_data(self):
        status, body = api("GET", f"/api/classes/{self.big_id}/students",
                           token=self.token("teacher6"))
        self.assertEqual(status, 200, body)
        self.assertFalse(body["privacy"]["contains_study_data"])
        self.assertEqual(body["count"], 6)
        self.assertEqual(len(body["students"]), 6)
        for item in body["students"]:
            self.assertEqual(set(item), {"username", "alias", "active"})
            self.assertTrue(item["username"].startswith("demo6_s0"))
            self.assertTrue(item["alias"].startswith("demo6_alias"))
        # 名单里不得出现分钟、记录数、自评等学习数据
        text_body = json.dumps(body, ensure_ascii=False)
        for forbidden in ("minutes", "sessions", "records", "rating", "leaderboard"):
            self.assertNotIn(forbidden, text_body)

        # 名单与匿名榜不冲突：4 人班匿名榜静默，但名单仍可看
        status, body = api("GET", f"/api/classes/{self.small_id}/students",
                           token=self.token("teacher4"))
        self.assertEqual(status, 200, body)
        self.assertEqual(body["count"], 4)
        status, board = api("GET", f"/api/classes/{self.small_id}/leaderboard",
                            token=self.token("teacher4"))
        self.assertTrue(board["suppressed"], "4 人班匿名榜仍应静默")

        # 跨班 / 学生一律 403
        status, _ = api("GET", f"/api/classes/{self.big_id}/students",
                        token=self.token("teacher4"))
        self.assertEqual(status, 403)
        status, _ = api("GET", f"/api/classes/{self.big_id}/students",
                        token=self.token("student"))
        self.assertEqual(status, 403)

        # 管理员可看
        status, body = api("GET", f"/api/classes/{self.big_id}/students",
                           token=self.token("admin"))
        self.assertEqual(status, 200, body)
        self.assertEqual(body["count"], 6)


if __name__ == "__main__":
    unittest.main()

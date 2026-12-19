"""班级汇总与小班保护集成测试（T3.2）。

需要 MySQL 与 FastAPI 运行、demo 账号可登录。

验证七件事：
1. 6 人班可以拿到班级汇总（人数 / 总分钟 / 人均 / 科目构成）；
2. 4 人班整段只回「人数不足，暂不展示」，连一个数字都没有；
3. 汇总里不存在任何个人明细字段，也没有"展开"参数可传；
4. 带上 include_details / student_id / expand 之类参数，返回与不带时完全一致；
5. 班主任只能看自己带的班，跨班 403；学生 403；管理员都可看；
6. 边界按"班级内有效学生数"实时判定：6 人变 5 人仍给汇总，变 4 人即静默；
7. 判定的口径与返回里的 student_count 一致。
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


def walk_keys(payload, path=""):
    if isinstance(payload, dict):
        for key, value in payload.items():
            yield path + "/" + key
            yield from walk_keys(value, path + "/" + key)
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            yield from walk_keys(item, f"{path}[{index}]")


class ClassSummaryTest(unittest.TestCase):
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

        with engine.begin() as conn:
            rows = conn.execute(
                text("SELECT id, class_name FROM classes WHERE class_name IN (:a, :b)"),
                {"a": BIG_CLASS, "b": SMALL_CLASS},
            ).mappings().all()
            ids = {row["class_name"]: int(row["id"]) for row in rows}
        if set(ids) != {BIG_CLASS, SMALL_CLASS}:
            raise unittest.SkipTest(f"数据库里缺少演示班级：{ids}")
        cls.big_id = ids[BIG_CLASS]
        cls.small_id = ids[SMALL_CLASS]

    def token(self, role):
        return self.tokens[role]

    def summary(self, class_id, token, query=""):
        return api("GET", f"/api/classes/{class_id}/summary{query}", token=token)

    # ---- 1. 6 人班：只给汇总 ----
    def test_01_big_class_receives_aggregate_only(self):
        status, body = self.summary(self.big_id, self.token("teacher6"))
        self.assertEqual(status, 200, body)
        self.assertFalse(body["suppressed"])
        self.assertEqual(body["privacy"]["student_count"], 6)
        self.assertEqual(body["privacy"]["threshold"], 5)
        self.assertFalse(body["privacy"]["detail_available"])
        self.assertEqual(
            set(body["totals"]),
            {"minutes", "sessions", "active_students", "avg_minutes_per_student"},
        )
        self.assertIsInstance(body["subjects"], list)
        for item in body["subjects"]:
            self.assertEqual(set(item), {"subject_id", "subject_name", "minutes", "ratio"})

    # ---- 2. 汇总里没有任何个人明细 ----
    def test_02_no_personal_detail_fields(self):
        status, body = self.summary(self.big_id, self.token("teacher6"))
        self.assertEqual(status, 200, body)
        forbidden = ("student_id", "student_key", "username", "alias",
                     "details", "detail", "leaderboard", "records", "students")
        keys = [key.rsplit("/", 1)[-1] for key in walk_keys(body)]
        for word in forbidden:
            self.assertNotIn(word, keys, f"汇总里不该出现 {word} 字段：{keys}")

    # ---- 3. 4 人班：一个数字都不给 ----
    def test_03_small_class_is_suppressed(self):
        status, body = self.summary(self.small_id, self.token("teacher4"))
        self.assertEqual(status, 200, body)
        self.assertTrue(body["suppressed"])
        self.assertEqual(body["message"], "人数不足，暂不展示")
        self.assertIsNone(body["totals"])
        self.assertEqual(body["subjects"], [])
        self.assertEqual(body["privacy"]["student_count"], 4)
        keys = [key.rsplit("/", 1)[-1] for key in walk_keys(body)]
        self.assertNotIn("minutes", keys)
        self.assertNotIn("avg_minutes_per_student", keys)

    # ---- 4. 改参数也拿不到明细 ----
    def test_04_query_parameters_cannot_expand(self):
        _, plain = self.summary(self.big_id, self.token("teacher6"))
        status, tampered = self.summary(
            self.big_id,
            self.token("teacher6"),
            "?include_details=true&expand=1&student_id=1&limit=100",
        )
        self.assertEqual(status, 200, tampered)
        self.assertEqual(tampered, plain, "带展开参数时返回结果必须与不带时完全一致")

    def test_05_small_class_cannot_be_expanded_either(self):
        _, plain = self.summary(self.small_id, self.token("teacher4"))
        status, tampered = self.summary(
            self.small_id, self.token("teacher4"), "?include_details=true&week=previous"
        )
        self.assertEqual(status, 200, tampered)
        if tampered["week"]["kind"] == plain["week"]["kind"]:
            self.assertEqual(tampered, plain)
        self.assertTrue(tampered["suppressed"])
        self.assertIsNone(tampered["totals"])

    # ---- 5. 角色边界 ----
    def test_06_teacher_cannot_read_other_class(self):
        status, body = self.summary(self.small_id, self.token("teacher6"))
        self.assertEqual(status, 403, body)

    def test_07_student_forbidden(self):
        status, body = self.summary(self.big_id, self.token("student"))
        self.assertEqual(status, 403, body)

    def test_08_admin_can_read_both_classes(self):
        for class_id in (self.big_id, self.small_id):
            status, body = self.summary(class_id, self.token("admin"))
            self.assertEqual(status, 200, body)
            self.assertIn("suppressed", body)

    # ---- 6. 边界按有效学生数实时判定 ----
    def test_09_threshold_follows_active_students(self):
        with engine.begin() as conn:
            ids = [
                int(item) for item in conn.execute(
                    text("""
                        SELECT id FROM users
                        WHERE class_id = :cid AND role = 'student' AND is_active = TRUE
                        ORDER BY id
                    """),
                    {"cid": self.big_id},
                ).scalars().all()
            ]
        self.assertGreaterEqual(len(ids), 6)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE users SET is_active = FALSE WHERE id = :uid"),
                    {"uid": ids[-1]},
                )
            status, body = self.summary(self.big_id, self.token("teacher6"))
            self.assertEqual(status, 200, body)
            self.assertFalse(body["suppressed"], "5 人仍在展示区间内")
            self.assertEqual(body["privacy"]["student_count"], 5)

            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE users SET is_active = FALSE WHERE id = :uid"),
                    {"uid": ids[-2]},
                )
            status, body = self.summary(self.big_id, self.token("teacher6"))
            self.assertEqual(status, 200, body)
            self.assertTrue(body["suppressed"], "降到 4 人必须静默")
            self.assertIsNone(body["totals"])
            self.assertEqual(body["privacy"]["student_count"], 4)
        finally:
            with engine.begin() as conn:
                for uid in ids[-2:]:
                    conn.execute(
                        text("UPDATE users SET is_active = TRUE WHERE id = :uid"),
                        {"uid": uid},
                    )

    def test_10_unknown_class_returns_404(self):
        status, body = self.summary(999999, self.token("admin"))
        self.assertEqual(status, 404, body)


if __name__ == "__main__":
    unittest.main()

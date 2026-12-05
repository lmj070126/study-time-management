"""管理端接口测试（T3.4）。

需要 MySQL 与 FastAPI 运行、demo 账号可登录。

验证：
1. 只有管理员能进管理端，班主任与学生一律 403；
2. 科目：新增、改名、停用、重名冲突 409、空名 422；
3. 勋章规则：改连续天数、停用后学生端判定返回 409（规则未启用）、恢复后正常；
4. 管理端**没有任何写学习时长的接口**：/api/admin 下不存在记录/分钟类端点，
   管理员调用学生专注接口也是 403。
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
TEST_SUBJECT = "[TEST] 物理"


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


def cleanup_subject():
    """清掉用例造过的科目（改名后会带后缀，所以按前缀清）。"""
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM subjects WHERE subject_name LIKE '[TEST]%'")
        )


class AdminConsoleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        cls.tokens = {
            "admin": login("demo_admin", password),
            "teacher": login("demo_teacher6", password),
            "student": login("demo6_s03", password),
        }
        missing = [name for name, token in cls.tokens.items() if not token]
        if missing:
            raise unittest.SkipTest(f"这些账号登录失败：{missing}")
        cleanup_subject()

    @classmethod
    def tearDownClass(cls):
        cleanup_subject()
        with engine.begin() as conn:
            conn.execute(text(
                "UPDATE badge_rules SET required_days = 7, enabled = TRUE "
                "WHERE badge_code = 'streak_7d'"
            ))

    def token(self, name):
        return self.tokens[name]

    # ---- 1. 权限 ----
    def test_01_non_admin_is_rejected(self):
        for name in ("teacher", "student"):
            status, _ = api("GET", "/api/admin/subjects", token=self.token(name))
            self.assertEqual(status, 403, f"{name} 不应能读科目")
            status, _ = api("POST", "/api/admin/subjects",
                            {"subject_name": "越权科目"}, token=self.token(name))
            self.assertEqual(status, 403, f"{name} 不应能建科目")
            status, _ = api("PATCH", "/api/admin/badge-rules/1",
                            {"required_days": 3}, token=self.token(name))
            self.assertEqual(status, 403, f"{name} 不应能改勋章规则")

    # ---- 2. 科目维护 ----
    def test_02_subject_crud(self):
        status, body = api("GET", "/api/admin/subjects", token=self.token("admin"))
        self.assertEqual(status, 200, body)
        self.assertGreaterEqual(len(body["subjects"]), 3)
        for item in body["subjects"]:
            self.assertEqual(set(item), {"subject_id", "subject_name", "enabled"})

        status, created = api("POST", "/api/admin/subjects",
                              {"subject_name": TEST_SUBJECT}, token=self.token("admin"))
        self.assertEqual(status, 201, created)
        subject_id = created["subject_id"]
        self.assertTrue(created["enabled"])

        status, duplicate = api("POST", "/api/admin/subjects",
                                {"subject_name": TEST_SUBJECT}, token=self.token("admin"))
        self.assertEqual(status, 409, duplicate)

        status, blank = api("POST", "/api/admin/subjects",
                            {"subject_name": "   "}, token=self.token("admin"))
        self.assertEqual(status, 422, blank)

        new_name = TEST_SUBJECT + "（改名）"
        status, renamed = api("PATCH", f"/api/admin/subjects/{subject_id}",
                              {"subject_name": new_name}, token=self.token("admin"))
        self.assertEqual(status, 200, renamed)
        self.assertEqual(renamed["subject_name"], new_name)

        status, disabled = api("PATCH", f"/api/admin/subjects/{subject_id}",
                               {"enabled": False}, token=self.token("admin"))
        self.assertEqual(status, 200, disabled)
        self.assertFalse(disabled["enabled"])

        status, _ = api("PATCH", "/api/admin/subjects/999999",
                        {"enabled": False}, token=self.token("admin"))
        self.assertEqual(status, 404)

    # ---- 3. 勋章规则 ----
    def test_03_badge_rule_maintenance(self):
        status, body = api("GET", "/api/admin/badge-rules", token=self.token("admin"))
        self.assertEqual(status, 200, body)
        self.assertTrue(body["rules"])
        rule = body["rules"][0]
        self.assertEqual(set(rule), {"rule_id", "badge_code", "badge_name",
                                     "required_days", "enabled"})

        status, updated = api("PATCH", f"/api/admin/badge-rules/{rule['rule_id']}",
                              {"required_days": 5}, token=self.token("admin"))
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["required_days"], 5)

        status, invalid = api("PATCH", f"/api/admin/badge-rules/{rule['rule_id']}",
                              {"required_days": 0}, token=self.token("admin"))
        self.assertEqual(status, 422, invalid)

        status, restored = api("PATCH", f"/api/admin/badge-rules/{rule['rule_id']}",
                               {"required_days": 7}, token=self.token("admin"))
        self.assertEqual(status, 200, restored)
        self.assertEqual(restored["required_days"], 7)

        status, _ = api("PATCH", "/api/admin/badge-rules/999999",
                        {"required_days": 7}, token=self.token("admin"))
        self.assertEqual(status, 404)

    def test_04_disabled_rule_blocks_student_evaluation(self):
        status, body = api("GET", "/api/admin/badge-rules", token=self.token("admin"))
        rule_id = body["rules"][0]["rule_id"]
        try:
            status, _ = api("PATCH", f"/api/admin/badge-rules/{rule_id}",
                            {"enabled": False}, token=self.token("admin"))
            self.assertEqual(status, 200)
            status, evaluate = api("POST", "/api/badges/evaluate",
                                   token=self.token("student"))
            self.assertEqual(status, 409, evaluate)
            self.assertEqual(evaluate.get("detail"), "勋章规则未启用")
        finally:
            api("PATCH", f"/api/admin/badge-rules/{rule_id}",
                {"enabled": True}, token=self.token("admin"))

    # ---- 4. 不存在"代记时长" ----
    def test_05_no_admin_endpoint_writes_study_time(self):
        spec = json.loads(urlopen(BASE_URL + "/openapi.json", timeout=15)
                          .read().decode("utf-8"))
        admin_paths = [path for path in spec["paths"] if path.startswith("/api/admin")]
        self.assertTrue(admin_paths, "应该存在管理端接口")
        for path in admin_paths:
            lowered = path.lower()
            for word in ("study", "record", "minute", "focus", "time"):
                self.assertNotIn(word, lowered, f"管理端不该出现 {path}")

        for method, path in (
            ("POST", "/api/admin/study-records"),
            ("POST", "/api/admin/subjects/1/minutes"),
            ("POST", "/api/admin/records"),
        ):
            status, _ = api(method, path, {"minutes": 30}, token=self.token("admin"))
            self.assertIn(status, (404, 405), f"{method} {path} 不应存在")

    def test_06_admin_cannot_write_study_time_as_student(self):
        with engine.begin() as conn:
            before = conn.execute(text("SELECT COUNT(*) FROM study_records")).scalar()
        status, body = api("POST", "/api/focus/start",
                           {"task_id": 1, "planned_minutes": 25},
                           token=self.token("admin"))
        self.assertEqual(status, 403, body)
        status, body = api("POST", "/api/focus/1/complete",
                           {"minutes": 25, "rating": 5}, token=self.token("admin"))
        self.assertEqual(status, 403, body)
        with engine.begin() as conn:
            after = conn.execute(text("SELECT COUNT(*) FROM study_records")).scalar()
        self.assertEqual(before, after, "管理员不得写入任何学习记录")


if __name__ == "__main__":
    unittest.main()

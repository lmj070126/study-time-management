"""管理员修改勋章规则后立即补发勋章（测试）。

前置：MySQL 与 FastAPI 运行，CLOUD_MODE=stub（需 9102 替身），demo 账号可登录。

流程：
1. 管理员把 required_days 改为 5（demo6_s03 连续 7 天应满足）；
2. 断言 PATCH 响应触发了一次补发扫描，且 user_badges 出现新记录；
3. 学生 /api/badges 返回的 required_days 同步为 5；
4. 结束后恢复 required_days=7 并重新颁奖，避免污染演示数据。

运行：set DEMO_PASSWORD=<演示密码>；python -m unittest tests.test_badge_rule_scan -v
"""

import json
import os
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import engine  # noqa: E402
from app.scheduled import run_scan  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
ADMIN = "demo_admin"
STUDENT = "demo6_s03"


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
        with urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


class BadgeRuleScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise unittest.SkipTest("未设置 DEMO_PASSWORD 环境变量")
        status, body = api("POST", "/api/auth/login",
                           {"username": ADMIN, "password": password})
        if status != 200:
            raise unittest.SkipTest(f"{ADMIN} 登录失败：{body}")
        cls.admin_token = body["access_token"]

        status, body = api("POST", "/api/auth/login",
                           {"username": STUDENT, "password": password})
        if status != 200:
            raise unittest.SkipTest(f"{STUDENT} 登录失败：{body}")
        cls.student_token = body["access_token"]

        status, payload = api("GET", "/api/admin/badge-rules", token=cls.admin_token)
        rules = payload.get("rules", []) if isinstance(payload, dict) else payload
        if status != 200 or not rules:
            raise unittest.SkipTest(f"读取勋章规则失败：{status} {payload}")
        cls.rule = next((r for r in rules if r.get("badge_code") == "streak_7d"), rules[0])
        cls.rule_id = cls.rule["rule_id"]
        cls.original_days = cls.rule["required_days"]

        # 清空已颁勋章，保证补发可观测
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM user_badges"))

    @classmethod
    def tearDownClass(cls):
        # 恢复规则并重新颁奖，保持演示数据完整
        with engine.begin() as conn:
            conn.execute(text("UPDATE badge_rules SET required_days = :d, enabled = TRUE WHERE id = :rid"),
                         {"d": cls.original_days, "rid": cls.rule_id})
            conn.execute(text("DELETE FROM user_badges"))
        with Session(engine) as session:
            try:
                run_scan(session, trigger="manual")
            except Exception:
                session.rollback()

    def test_patch_rule_awards_eligible_students_immediately(self):
        status, body = api("PATCH", f"/api/admin/badge-rules/{self.rule_id}",
                           {"required_days": 5}, self.admin_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["required_days"], 5)

        scan = body.get("badge_scan") or {}
        self.assertEqual(scan.get("state"), "ok", f"修改规则后应触发补发扫描：{scan}")
        self.assertGreaterEqual(scan.get("inserted", 0), 1,
                                "连续 7 天的学生应在新门槛 5 天下立即获勋章")

        with engine.begin() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM user_badges")).scalar()
        self.assertGreaterEqual(count, 1, "user_badges 应出现新记录")

        # 学生端读取到的门槛同步更新，文案随 required_days 变化
        status, badges = api("GET", "/api/badges", token=self.student_token)
        self.assertEqual(status, 200, badges)
        self.assertEqual(badges["progress"]["required_days"], 5)
        self.assertGreaterEqual(len(badges["badges"]), 1)


if __name__ == "__main__":
    unittest.main()

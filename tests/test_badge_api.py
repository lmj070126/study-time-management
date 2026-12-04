"""勋章接口集成测试（需本地 FastAPI 运行、demo 账号可登录）。

验证三件事：
1. 判定接口的返回字段完整；
2. 重复调用不会产生第二条勋章（幂等）；
3. 勋章列表里同一连续期不出现重复记录。
"""

import json
import os
import unittest
from getpass import getpass
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"
STUDENT = os.getenv("BADGE_STUDENT", "demo6_s03")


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


class BadgeApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        status, login = api("POST", "/api/auth/login",
                            {"username": STUDENT, "password": password})
        if status != 200:
            raise unittest.SkipTest(f"登录失败，跳过：{login}")
        cls.token = login["access_token"]

    def test_evaluate_returns_full_contract(self):
        status, body = api("POST", "/api/badges/evaluate", token=self.token)
        self.assertEqual(status, 200, body)
        for key in ("awarded", "badge_code", "badge_name", "streak_days",
                    "required_days", "today"):
            self.assertIn(key, body)
        self.assertIsInstance(body["awarded"], bool)

    def test_second_call_awards_nothing_new(self):
        api("POST", "/api/badges/evaluate", token=self.token)
        status, second = api("POST", "/api/badges/evaluate", token=self.token)
        self.assertEqual(status, 200, second)
        self.assertFalse(second["awarded"], "已颁发过的连续期不应再次颁发")

    def test_no_duplicate_badge_for_same_streak(self):
        status, listing = api("GET", "/api/badges", token=self.token)
        self.assertEqual(status, 200, listing)
        starts = [
            (item["badge_code"], item["streak_start_date"])
            for item in listing["badges"]
        ]
        self.assertEqual(len(starts), len(set(starts)), "同一连续期出现了重复勋章")
        self.assertIn("streak_days", listing["progress"])

    def test_teacher_cannot_read_student_badges(self):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        status, login = api("POST", "/api/auth/login",
                            {"username": "demo_teacher6", "password": password})
        if status != 200:
            self.skipTest(f"教师账号登录失败：{login}")
        status, body = api("GET", "/api/badges", token=login["access_token"])
        self.assertEqual(status, 403, body)


if __name__ == "__main__":
    unittest.main()

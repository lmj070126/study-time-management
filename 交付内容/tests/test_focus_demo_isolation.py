"""Live regression: fast demo completion must not create study_records.

Opt-in only. Requires a disposable local database, a running FastAPI server,
FOCUS_DEMO_MODE=true in backend/.env, and a seeded student account.

PowerShell:
  $env:RUN_LIVE_FOCUS_DEMO_TEST = "1"
  & ".\\backend\\.venv\\Scripts\\python.exe" -m unittest tests.test_focus_demo_isolation -v

Will create one [TEST] task and a test focus session, but no study record.
"""

import json
import os
import time
import unittest
from getpass import getpass
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")


def api(method, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(BASE_URL + path, data=payload, headers=headers, method=method)
    try:
        with urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8") or "{}")


@unittest.skipUnless(os.getenv("RUN_LIVE_FOCUS_DEMO_TEST") == "1", "opt-in live test")
class FocusDemoIsolationTest(unittest.TestCase):
    def test_ten_second_demo_does_not_generate_record(self):
        password = os.getenv("DEMO_PASSWORD") or getpass("演示账号密码（隐藏）: ")
        status, login = api("POST", "/api/auth/login", {
            "username": "demo6_s01", "password": password,
        })
        self.assertEqual(status, 200, login)
        token = login["access_token"]

        status, subjects = api("GET", "/api/tasks/subjects", token=token)
        self.assertEqual(status, 200, subjects)
        self.assertTrue(subjects)
        status, task = api("POST", "/api/tasks", {
            "subject_id": subjects[0]["id"],
            "title": "[TEST] ten-second demo isolation",
        }, token)
        self.assertEqual(status, 201, task)

        status, before = api("GET", "/api/focus/records", token=token)
        self.assertEqual(status, 200, before)
        old_ids = {row["id"] for row in before}
        session_id = None
        completed = False
        try:
            status, started = api("POST", "/api/focus/start", {
                "task_id": task["id"],
                "planned_minutes": 25,
                "rest_minutes": 5,
                "test_mode": True,
            }, token)
            self.assertEqual(status, 201, started)
            session_id = started["session_id"]
            self.assertTrue(started["is_test"])

            status, early = api("POST", f"/api/focus/{session_id}/complete", {
                "rating": 5,
            }, token)
            self.assertEqual(status, 409, early)

            time.sleep(11)
            status, result = api("POST", f"/api/focus/{session_id}/complete", {
                "rating": 5,
            }, token)
            self.assertEqual(status, 200, result)
            completed = True
            self.assertEqual(result["minutes"], 0)
            self.assertTrue(result["is_test"])
            self.assertFalse(result["already_completed"])

            status, retry = api("POST", f"/api/focus/{session_id}/complete", {
                "rating": 1,
            }, token)
            self.assertEqual(status, 200, retry)
            self.assertTrue(retry["already_completed"])
            self.assertEqual(retry["minutes"], 0)

            status, after = api("GET", "/api/focus/records", token=token)
            self.assertEqual(status, 200, after)
            self.assertEqual({row["id"] for row in after}, old_ids)
            self.assertFalse(any(row["focus_session_id"] == session_id for row in after))
        finally:
            if session_id is not None and not completed:
                api("POST", f"/api/focus/{session_id}/abandon", {}, token)


if __name__ == "__main__":
    unittest.main()

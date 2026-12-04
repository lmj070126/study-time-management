"""并发双击"结束专注"的回归测试。

背景：第一次实现时，第二个并发请求会返回 409 "Completed session is missing
its record"，原因是 _record() 用了普通 SELECT，读的是事务快照；改成加锁读
（当前读）后两个请求都返回 200，其中一个 already_completed=true。

运行前提：本地 FastAPI 已在 http://127.0.0.1:8000 运行，demo 账号可登录。
demo 密码通过环境变量 DEMO_PASSWORD 传入，未设置时交互输入。
测试会创建一个新任务并等待约 65 秒真实时间。
"""

import json
import os
import threading
import time
import unittest
from getpass import getpass
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"
STUDENT = "demo6_s01"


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
        with urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


class ConcurrentCompleteTest(unittest.TestCase):
    def test_double_click_produces_single_record(self):
        password = os.getenv("DEMO_PASSWORD") or getpass("DEMO 密码: ")
        status, login = api("POST", "/api/auth/login",
                            {"username": STUDENT, "password": password})
        self.assertEqual(status, 200, login)
        token = login["access_token"]

        stamp = int(time.time())
        status, task = api("POST", "/api/tasks",
                           {"subject_id": 1,
                            "title": f"[CHECK] 并发回归 {stamp}"}, token)
        self.assertEqual(status, 201, task)

        status, session = api("POST", "/api/focus/start",
                              {"task_id": task["id"], "planned_minutes": 1,
                               "rest_minutes": 5}, token)
        self.assertEqual(status, 201, session)
        session_id = session["session_id"]

        time.sleep(65)

        responses = []

        def complete():
            responses.append(api("POST", f"/api/focus/{session_id}/complete",
                                 {"rating": 4}, token))

        threads = [threading.Thread(target=complete) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(responses), 2)
        for code, body in responses:
            self.assertEqual(code, 200, body)

        flags = sorted(body["already_completed"] for _, body in responses)
        self.assertEqual(flags, [False, True])
        ids = {body["id"] for _, body in responses}
        self.assertEqual(len(ids), 1, "两个请求应命中同一条记录")


if __name__ == "__main__":
    unittest.main()

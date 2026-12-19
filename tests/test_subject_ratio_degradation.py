"""T2.2 科目占比云端降级的路由级测试（真实 MySQL + 本地替身 9101，免 HTTP 登录）。

直接调用 analytics.subject_ratio 路由函数，绕过登录鉴权（鉴权由
test_week2_regression 的教师 403 用例覆盖），验证：
- 替身 error(HTTP 500) 与 slow(响应超时) 时，路由抛 503「统计暂不可用」；
- 降级路径不返回 subjects / total_minutes 等任何统计数字；
- 替身 ok 时正常返回 source=cloud 的载荷。

前置：MySQL 已启动、cloud/subject_ratio/local_stub.py 监听 9101。
任一前置缺失则整体 skip，不把环境问题误报成代码缺陷。
"""

import json
import os
import sys
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import analytics  # noqa: E402
from app.cloud_client import _positive_float  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402


def _timeout_seconds() -> float:
    """与 cloud_client._invoke 一致地解析 CLOUD_TIMEOUT_SECONDS（缺失/非法回落 3s）。"""
    return _positive_float(os.getenv("CLOUD_TIMEOUT_SECONDS"), 3.0)

MODE_FILE = ROOT / "cloud" / "subject_ratio" / "mode.txt"
UTC_PLUS_8 = timezone(timedelta(hours=8))


def _pick_student_id() -> int | None:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id FROM users WHERE username = 'demo4_s04'")
        ).first()
        if row:
            return int(row[0])
        row = conn.execute(
            text("SELECT id FROM users WHERE role = 'student' ORDER BY id LIMIT 1")
        ).first()
        return int(row[0]) if row else None


def _stub_alive() -> bool:
    try:
        request = urllib.request.Request(
            "http://127.0.0.1:9101/",
            data=json.dumps({"student_id": 1, "records": []}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


class SubjectRatioDegradationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"MySQL 不可用，跳过降级测试：{exc}")
        cls.student_id = _pick_student_id()
        if not cls.student_id:
            raise unittest.SkipTest("没有学生账号可用于降级测试")
        if not _stub_alive():
            raise unittest.SkipTest("云函数替身 9101 未启动，跳过降级测试")

    def setUp(self):
        MODE_FILE.write_text("ok", encoding="utf-8")

    def tearDown(self):
        MODE_FILE.write_text("ok", encoding="utf-8")

    def _call_route(self):
        with SessionLocal() as db:
            return analytics.subject_ratio(user={"id": self.student_id}, db=db)

    def test_error_mode_returns_503_without_statistics(self):
        MODE_FILE.write_text("error", encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx:
            self._call_route()
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.detail, "统计暂不可用")
        # 降级 detail 是纯提示语，不携带任何科目/分钟数字
        self.assertNotIn("subjects", str(ctx.exception.detail))
        self.assertNotIn("total_minutes", str(ctx.exception.detail))

    def test_slow_mode_timeout_returns_503(self):
        if _timeout_seconds() >= 6:
            self.skipTest("后端超时≥替身延迟(6s)，slow 模式不会触发超时")
        MODE_FILE.write_text("slow", encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx:
            self._call_route()
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.detail, "统计暂不可用")

    def test_ok_mode_returns_cloud_payload(self):
        MODE_FILE.write_text("ok", encoding="utf-8")
        result = self._call_route()
        self.assertEqual(result["source"], "cloud")
        self.assertIn("subjects", result)
        self.assertIn("total_minutes", result)


if __name__ == "__main__":
    unittest.main()

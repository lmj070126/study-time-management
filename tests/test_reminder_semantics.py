"""T2.4 的离线和并发语义测试（不依赖 MySQL，CI 也能跑）。

为什么单独存在：test_reminder_concurrency.py 依赖真实 MySQL，没有数据库时会整体 skip，
而"并发下只提示一次"恰恰是 T2.4 的核心验收点。这里用 mock 会话把语义钉死：

- 唯一键冲突（MySQL 1062）视为"对端已写"：should_remind=False、already_reminded=True；
- 其他完整性错误（如外键 1452）不能被误判成"已提醒"，必须走 503；
- 正常首次插入：should_remind=True。

同时验证实现不再依赖 INSERT ... ON DUPLICATE KEY UPDATE 的 rowcount
（SQLAlchemy 的 MySQL 连接带 CLIENT_FOUND_ROWS，那条路会把 no-op 更新算成 1）。
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import pymysql
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi import HTTPException  # noqa: E402

from app import reminders  # noqa: E402


def _minutes_result(minutes: int):
    result = MagicMock()
    result.scalar_one.return_value = minutes
    return result


def _no_mark_result():
    result = MagicMock()
    result.first.return_value = None
    return result


def _session(minutes: int, insert_behavior: str):
    """构造一个只会被调用三次的会话：查分钟、查标记、执行插入。"""
    db = MagicMock()
    calls = {"n": 0}

    def execute(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _minutes_result(minutes)
        if calls["n"] == 2:
            return _no_mark_result()
        if insert_behavior == "duplicate":
            raise IntegrityError(
                "INSERT INTO daily_reminders ...",
                {},
                pymysql.err.IntegrityError(
                    1062, "Duplicate entry '10-2026-12-19-break_180' for key 'uk_daily_reminder'"
                ),
            )
        if insert_behavior == "foreign_key":
            raise IntegrityError(
                "INSERT INTO daily_reminders ...",
                {},
                pymysql.err.IntegrityError(1452, "Cannot add or update a child row"),
            )
        return MagicMock()

    db.execute.side_effect = execute

    # __exit__ 必须返回 False，否则 MagicMock 会吞掉 IntegrityError
    nested = MagicMock()
    nested.__enter__.return_value = None
    nested.__exit__.return_value = False
    db.begin_nested.return_value = nested
    return db


class ReminderSemanticsTest(unittest.TestCase):
    def test_first_insert_reminds(self):
        body = reminders.check_break_reminder({"id": 10}, _session(180, "ok"))
        self.assertTrue(body["should_remind"])
        self.assertTrue(body["already_reminded"])
        self.assertEqual(body["minutes_today"], 180)

    def test_duplicate_key_is_treated_as_already_reminded(self):
        """并发对手已插入：本次不提示，但必须是 already_reminded=true。"""
        body = reminders.check_break_reminder({"id": 10}, _session(180, "duplicate"))
        self.assertFalse(body["should_remind"], body)
        self.assertTrue(body["already_reminded"], body)

    def test_other_integrity_error_is_not_swallowed(self):
        """外键等非唯一键错误不能伪装成"已提醒"，必须降级 503。"""
        with self.assertRaises(HTTPException) as ctx:
            reminders.check_break_reminder({"id": 10}, _session(180, "foreign_key"))
        self.assertEqual(ctx.exception.status_code, 503)

    def test_below_threshold_never_inserts(self):
        db = _session(179, "ok")
        body = reminders.check_break_reminder({"id": 10}, db)
        self.assertFalse(body["should_remind"])
        # 只查了分钟和标记，没有发起插入
        self.assertEqual(db.execute.call_count, 2)
        db.begin_nested.assert_not_called()


if __name__ == "__main__":
    unittest.main()

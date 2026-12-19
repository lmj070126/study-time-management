"""180 分钟休息提醒的并发幂等测试（T2.4）。

不经过 HTTP 登录，直接用真实 MySQL + 独立 Session 并发调用
reminders.check_break_reminder，模拟多个请求同时跨过 180 分钟阈值：

- 8 个线程同时检查，恰好 1 个 should_remind=true；
- 竞争失败的请求也返回 already_reminded=true（当天标记已存在）；
- daily_reminders 表中该学生当天该类型只有 1 行（唯一键兜底）。

前置：本地 MySQL 已启动且 backend/.env 可连 study_time_db。
MySQL 不可用时整体 skip，不把环境问题误报成代码缺陷。
"""

import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import reminders  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402

UTC_PLUS_8 = timezone(timedelta(hours=8))
REMINDER_TYPE = "break_180"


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


def _clear_mark(student_id: int, day) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                DELETE FROM daily_reminders
                WHERE student_id = :sid AND study_date = :day
                  AND reminder_type = :rtype
            """),
            {"sid": student_id, "day": day, "rtype": REMINDER_TYPE},
        )


def _count_mark(student_id: int, day) -> int:
    with engine.connect() as conn:
        return int(conn.execute(
            text("""
                SELECT COUNT(*) FROM daily_reminders
                WHERE student_id = :sid AND study_date = :day
                  AND reminder_type = :rtype
            """),
            {"sid": student_id, "day": day, "rtype": REMINDER_TYPE},
        ).scalar_one())


class ReminderConcurrencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"MySQL 不可用，跳过提醒并发测试：{exc}")
        cls.student_id = _pick_student_id()
        if not cls.student_id:
            raise unittest.SkipTest("没有学生账号可用于提醒并发测试")
        cls.today = datetime.now(UTC_PLUS_8).date()

    def setUp(self):
        _clear_mark(self.student_id, self.today)

    def tearDown(self):
        _clear_mark(self.student_id, self.today)

    def test_serial_repeat_check_reminds_only_once(self):
        """串行两次：第一次提示，第二次不提示但已标记。"""
        with patch.object(reminders, "_minutes_today", return_value=180):
            with SessionLocal() as db:
                first = reminders.check_break_reminder(
                    {"id": self.student_id}, db
                )
            with SessionLocal() as db:
                second = reminders.check_break_reminder(
                    {"id": self.student_id}, db
                )

        self.assertTrue(first["should_remind"], first)
        self.assertFalse(second["should_remind"], second)
        self.assertTrue(second["already_reminded"], second)
        self.assertEqual(_count_mark(self.student_id, self.today), 1)

    def test_concurrent_checks_remind_exactly_once(self):
        """8 个并发请求同时跨过阈值：只提示一次、库里只一行。"""
        results: list[dict] = []
        errors: list[Exception] = []
        barrier = threading.Barrier(8)

        def worker():
            try:
                barrier.wait()
                with SessionLocal() as db:
                    # _minutes_today 已在主线程 patch 为 180，全局生效
                    resp = reminders.check_break_reminder(
                        {"id": self.student_id}, db
                    )
                results.append(resp)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        with patch.object(reminders, "_minutes_today", return_value=180):
            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        self.assertFalse(errors, f"并发请求出现异常：{errors}")
        self.assertEqual(len(results), 8)
        fired = [r for r in results if r["should_remind"]]
        self.assertEqual(len(fired), 1, f"应恰好一个请求提示，实际 {len(fired)}")
        self.assertTrue(
            all(r["already_reminded"] for r in results),
            "竞争失败方也应返回 already_reminded=true",
        )
        self.assertEqual(
            _count_mark(self.student_id, self.today), 1,
            "并发提交后 daily_reminders 应只有一行当天标记",
        )


    def test_repeated_rounds_each_fire_exactly_once(self):
        """连续多轮并发：每轮都必须恰好 1 次 should_remind。

        单轮通过不代表没问题——rowcount 误判只在特定锁等待时序下出现，
        所以用多轮把偶发情况打成稳定可复现的断言。
        """
        rounds = 10
        workers = 8
        problems: list[str] = []

        for round_index in range(rounds):
            _clear_mark(self.student_id, self.today)
            results: list[dict] = []
            errors: list[Exception] = []
            barrier = threading.Barrier(workers)

            def worker():
                try:
                    barrier.wait()
                    with SessionLocal() as db:
                        results.append(
                            reminders.check_break_reminder(
                                {"id": self.student_id}, db
                            )
                        )
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            with patch.object(reminders, "_minutes_today", return_value=180):
                threads = [threading.Thread(target=worker) for _ in range(workers)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()

            fired = sum(1 for item in results if item["should_remind"])
            rows = _count_mark(self.student_id, self.today)
            if errors or fired != 1 or rows != 1:
                problems.append(
                    f"第 {round_index} 轮：fired={fired} rows={rows} "
                    f"errors={[type(e).__name__ for e in errors]}"
                )

        _clear_mark(self.student_id, self.today)
        self.assertFalse(problems, "多轮并发存在偏差：" + "；".join(problems))


if __name__ == "__main__":
    unittest.main()

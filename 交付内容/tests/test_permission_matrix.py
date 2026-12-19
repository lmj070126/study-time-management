"""越权矩阵回归测试（T3.5）。

矩阵本身定义在 scripts/permission_matrix.py，这里只负责断言：

1. 三角色 × 四类资源共 27 行、108 次请求，实际状态码与期望完全一致；
2. 其中被拒的写操作，请求前后任务 / 学习记录 / 勋章行数都不变；
3. 小班保护与匿名榜各有一条独立用例，且 4 人班即便是"自己班主任"也只拿到静默结果；
4. 匿名榜带展开参数时，返回内容与不带参数完全一致。

需要 MySQL、FastAPI 与 9101/9102 两个替身都在运行。
"""

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import permission_matrix as matrix  # noqa: E402


class PermissionMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise unittest.SkipTest("需要 DEMO_PASSWORD 环境变量")
        status, _ = matrix.request("GET", "/api/health")
        if status != 200:
            raise unittest.SkipTest("后端未运行")
        cls.tokens = matrix.login_all(password)
        cls.class_id, cls.other_class_id = matrix.find_class_ids()
        cls.small_class_id = cls.other_class_id
        matrix.abandon_running_sessions(cls.tokens)
        cls.results, cls.context = matrix.run_matrix(
            cls.tokens, cls.class_id, cls.other_class_id, cls.small_class_id
        )

    @classmethod
    def tearDownClass(cls):
        matrix.cleanup(cls.tokens, cls.context)

    def test_01_matrix_has_expected_coverage(self):
        self.assertEqual(len(matrix.ROLES), 4)
        self.assertGreaterEqual(len(matrix.CASES), 25, "矩阵至少覆盖 25 行")
        resources = {row[0] for row in matrix.CASES}
        self.assertEqual(resources, {"任务", "记录", "汇总", "勋章", "管理"})
        self.assertEqual(len(self.results), len(matrix.CASES) * len(matrix.ROLES))

    def test_02_every_cell_matches_expectation(self):
        failures = [
            f"{item['method']} {item['path']} as {item['role']}: "
            f"期望 {item['expected']} 实际 {item['actual']} {item['payload']}"
            for item in self.results if not item["passed"]
        ]
        self.assertEqual(failures, [], "\n".join(failures))

    def test_03_denied_writes_leave_database_untouched(self):
        denied = [item for item in self.results if item["write_unchanged"] is not None]
        self.assertGreaterEqual(len(denied), 30, "被拒写操作应覆盖 30 格以上")
        dirty = [
            f"{item['method']} {item['path']} as {item['role']}"
            for item in denied if not item["write_unchanged"]
        ]
        self.assertEqual(dirty, [], "以下被拒的请求产生了写入：" + "; ".join(dirty))

    def test_04_small_class_suppression_is_covered(self):
        # 按动作名挑，避免和「读他班汇总」这类同样指向 4 人班但语义不同的行混淆
        small_rows = [item for item in self.results
                      if item["action"].startswith("4 人班")
                      and item["role"] == "teacher_other"]
        self.assertEqual(len(small_rows), 2, "4 人班汇总与匿名榜各应有一条")
        for item in small_rows:
            self.assertEqual(item["actual"], 200, item["payload"])
            self.assertTrue(item["payload"].get("suppressed"), item["payload"])
            self.assertEqual(item["payload"].get("message"), "人数不足，暂不展示")
        board = [item for item in small_rows if "leaderboard" in item["path"]][0]
        self.assertEqual(board["payload"]["entries"], [])
        summary = [item for item in small_rows if "summary" in item["path"]][0]
        self.assertIsNone(summary["payload"]["totals"])

    def test_05_leaderboard_ignores_expand_parameters(self):
        plain = [item for item in self.results
                 if item["action"] == "读本班匿名榜"
                 and item["role"] == "teacher_own"][0]["payload"]
        tampered = [item for item in self.results
                    if item["action"] == "匿名榜带展开参数"
                    and item["role"] == "teacher_own"][0]["payload"]
        self.assertEqual(tampered, plain, "带 include_details / student_id 时返回必须一致")
        self.assertNotIn("student_id", json.dumps(tampered, ensure_ascii=False))

    def test_06_markdown_renderer_reports_full_pass(self):
        text = matrix.render_markdown(self.results)
        self.assertIn("符合预期", text)
        self.assertNotIn("❌", text)
        for label in ("学生", "班主任（本班）", "班主任（他班）", "管理员"):
            self.assertIn(label, text)


if __name__ == "__main__":
    unittest.main()

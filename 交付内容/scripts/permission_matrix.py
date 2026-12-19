# -*- coding: utf-8 -*-
"""三角色 × 四类资源的越权矩阵（T3.5）。

同一份矩阵定义同时被两处使用：
    tests/test_permission_matrix.py    逐格断言「实际状态 == 期望状态」
    python scripts/permission_matrix.py --write-md docs/week3-permission-matrix.md
                                        把执行结果写成表格文档（证据，不是手抄）

矩阵里的每个"被拒的写操作"都必须同时满足两条：
    1. 状态码是 403（角色不允许）、404（看不到的对象，不泄露存在性）或 401（缺内部令牌）；
    2. 该请求前后，任务 / 学习记录 / 勋章三类表的行数一行都没变。

四个角色：
    student       demo6_s01（6 人班学生）
    teacher_own   demo_teacher6（6 人班班主任）
    teacher_other demo_teacher4（4 人班班主任，是"他班"视角）
    admin         demo_admin
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")
ROOT = Path(__file__).resolve().parents[1]

ROLES = {
    "student": "demo6_s01",
    "teacher_own": "demo_teacher6",
    "teacher_other": "demo_teacher4",
    "admin": "demo_admin",
}
ROLE_LABELS = {
    "student": "学生",
    "teacher_own": "班主任（本班）",
    "teacher_other": "班主任（他班）",
    "admin": "管理员",
}

MATRIX_TAG = "[MATRIX]"

# (资源, 动作, 方法, 路径, {角色: 期望状态}, 是否写操作)
CASES = [
    # ---- 任务 ----
    ("任务", "读自己的任务列表", "GET", "/api/tasks",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("任务", "新建任务", "POST", "/api/tasks",
     {"student": 201, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("任务", "修改自己的任务", "PATCH", "/api/tasks/{edit_task_id}",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("任务", "伪造任务 id 修改", "PATCH", "/api/tasks/999999",
     {"student": 404, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),

    # ---- 记录 ----
    ("记录", "读专注会话列表", "GET", "/api/focus",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("记录", "读学习记录", "GET", "/api/focus/records",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("记录", "开始一次专注", "POST", "/api/focus/start",
     {"student": 201, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("记录", "伪造会话 id 结束", "POST", "/api/focus/999999/complete",
     {"student": 404, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("记录", "伪造会话 id 放弃", "POST", "/api/focus/999999/abandon",
     {"student": 404, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("记录", "读学生统计总览", "GET", "/api/analytics/overview",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("记录", "读个人周报", "GET", "/api/analytics/weekly-report",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("记录", "读科目占比（云端）", "GET", "/api/analytics/subject-ratio",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),

    # ---- 汇总 ----
    ("汇总", "读班级清单", "GET", "/api/classes",
     {"student": 403, "teacher_own": 200, "teacher_other": 200, "admin": 200}, False),
    ("汇总", "读本班汇总", "GET", "/api/classes/{class_id}/summary",
     {"student": 403, "teacher_own": 200, "teacher_other": 403, "admin": 200}, False),
    ("汇总", "读他班汇总", "GET", "/api/classes/{other_class_id}/summary",
     {"student": 403, "teacher_own": 403, "teacher_other": 200, "admin": 200}, False),
    ("汇总", "读本班匿名榜", "GET", "/api/classes/{class_id}/leaderboard",
     {"student": 403, "teacher_own": 200, "teacher_other": 403, "admin": 200}, False),
    ("汇总", "匿名榜带展开参数", "GET",
     "/api/classes/{class_id}/leaderboard?include_details=true&student_id=1",
     {"student": 403, "teacher_own": 200, "teacher_other": 403, "admin": 200}, False),
    ("汇总", "不存在的班级", "GET", "/api/classes/999999/summary",
     {"student": 404, "teacher_own": 404, "teacher_other": 404, "admin": 404}, False),
    # 小班保护的独立用例：4 人班对"自己班主任"也只回静默，对别的班主任直接 403
    ("汇总", "4 人班汇总（小班保护）", "GET",
     "/api/classes/{small_class_id}/summary",
     {"student": 403, "teacher_own": 403, "teacher_other": 200, "admin": 200}, False),
    ("汇总", "4 人班匿名榜（小班保护）", "GET",
     "/api/classes/{small_class_id}/leaderboard",
     {"student": 403, "teacher_own": 403, "teacher_other": 200, "admin": 200}, False),

    # ---- 勋章 ----
    ("勋章", "读我的勋章", "GET", "/api/badges",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("勋章", "触发一次判定", "POST", "/api/badges/evaluate",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, True),
    ("勋章", "读今日提醒状态", "GET", "/api/reminders/today",
     {"student": 200, "teacher_own": 403, "teacher_other": 403, "admin": 403}, False),
    ("勋章", "内部扫描无令牌", "POST", "/api/internal/badges/scan",
     {"student": 401, "teacher_own": 401, "teacher_other": 401, "admin": 401}, True),

    # ---- 管理（改配置） ----
    ("管理", "读科目字典", "GET", "/api/admin/subjects",
     {"student": 403, "teacher_own": 403, "teacher_other": 403, "admin": 200}, False),
    ("管理", "改勋章规则天数", "PATCH", "/api/admin/badge-rules/1",
     {"student": 403, "teacher_own": 403, "teacher_other": 403, "admin": 200}, True),
    ("管理", "伪造代记时长接口", "POST", "/api/admin/study-records",
     {"student": 404, "teacher_own": 404, "teacher_other": 404, "admin": 404}, True),
]


def request(method, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    url = path if path.startswith("http") else BASE + path
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def login_all(password):
    tokens = {}
    for role, username in ROLES.items():
        status, body = request("POST", "/api/auth/login",
                               {"username": username, "password": password})
        if status != 200:
            raise SystemExit(f"{username} 登录失败：{body}")
        tokens[role] = body["access_token"]
    return tokens


def _engine():
    sys.path.insert(0, str(ROOT / "backend"))
    from app.database import engine  # noqa: PLC0415

    return engine


def find_class_ids():
    from sqlalchemy import text  # noqa: PLC0415

    with _engine().begin() as conn:
        rows = conn.execute(text("SELECT id, class_name FROM classes")).mappings().all()
    mapping = {row["class_name"]: int(row["id"]) for row in rows}
    return mapping["DEMO-Class-6"], mapping["DEMO-Class-4"]


def db_counts():
    from sqlalchemy import text  # noqa: PLC0415

    with _engine().begin() as conn:
        return {
            "tasks": int(conn.execute(text("SELECT COUNT(*) FROM tasks")).scalar()),
            "study_records": int(
                conn.execute(text("SELECT COUNT(*) FROM study_records")).scalar()),
            "user_badges": int(
                conn.execute(text("SELECT COUNT(*) FROM user_badges")).scalar()),
        }


def build_payload(method, path_template, context):
    if method == "GET" or method == "DELETE":
        return None
    if path_template == "/api/tasks":
        return {"title": f"{MATRIX_TAG} 越权矩阵新建任务", "subject_id": 1}
    if path_template.startswith("/api/tasks/"):
        return {"status": "in_progress"}
    if path_template == "/api/focus/start":
        return {"task_id": context["focus_task_id"], "planned_minutes": 25}
    if path_template.endswith("/complete"):
        return {"rating": 5}
    if path_template.startswith("/api/admin/badge-rules/"):
        return {"required_days": 7}
    if path_template.startswith("/api/admin/study-records"):
        return {"student_id": 1, "minutes": 60}
    return {}


def abandon_running_sessions(tokens):
    """先把该学生遗留的 running 会话收掉，否则「开始专注」会返回 409。"""
    status, body = request("GET", "/api/focus", None, tokens["student"])
    if status != 200:
        return
    items = body if isinstance(body, list) else body.get("sessions", [])
    for item in items:
        if item.get("status") == "running":
            request("POST", f"/api/focus/{item['id']}/abandon", {}, tokens["student"])


def run_matrix(tokens, class_id, other_class_id, small_class_id):
    """逐格执行；被拒的写操作额外做一次前后的行数对账。"""
    results = []
    context = {"focus_task_id": 0}

    abandon_running_sessions(tokens)

    # 两个靶子：一个给「改任务」用，一个给「开始专注」用，互不干扰
    status, body = request("POST", "/api/tasks",
                           {"title": f"{MATRIX_TAG} 目标任务", "subject_id": 1},
                           tokens["student"])
    if status == 201:
        context["edit_task_id"] = body["id"]
    status, body = request("POST", "/api/tasks",
                           {"title": f"{MATRIX_TAG} 专注任务", "subject_id": 1},
                           tokens["student"])
    if status == 201:
        context["focus_task_id"] = body["id"]

    for resource, action, method, path_template, expectations, is_write in CASES:
        for role, expected in expectations.items():
            path = path_template.format(
                class_id=class_id,
                other_class_id=other_class_id,
                small_class_id=small_class_id,
                edit_task_id=context.get("edit_task_id") or 999999,
            )
            payload = build_payload(method, path_template, context)
            denied_write = is_write and expected >= 400
            before = db_counts() if denied_write else None
            status, body = request(method, path, payload, tokens[role])
            after = db_counts() if denied_write else None
            results.append({
                "resource": resource,
                "action": action,
                "method": method,
                "path": path,
                "role": role,
                "expected": expected,
                "actual": status,
                "passed": status == expected,
                "write_unchanged": None if not denied_write else before == after,
                "payload": body,
            })
    return results, context


def cleanup(tokens, context):
    """清掉矩阵造出来的数据，不依赖用例顺序。"""
    from sqlalchemy import bindparam, text  # noqa: PLC0415

    engine = _engine()
    with engine.begin() as conn:
        ids = [
            int(item) for item in conn.execute(
                text("SELECT id FROM tasks WHERE title LIKE :tag"),
                {"tag": MATRIX_TAG + "%"},
            ).scalars().all()
        ]
        if ids:
            params = {"ids": ids}
            conn.execute(
                text("DELETE FROM study_records WHERE focus_session_id IN "
                     "(SELECT id FROM focus_sessions WHERE task_id IN :ids)")
                .bindparams(bindparam("ids", expanding=True)), params)
            conn.execute(
                text("DELETE FROM focus_sessions WHERE task_id IN :ids")
                .bindparams(bindparam("ids", expanding=True)), params)
            conn.execute(
                text("DELETE FROM tasks WHERE id IN :ids")
                .bindparams(bindparam("ids", expanding=True)), params)


def render_markdown(results):
    lines = [
        "# 第 3 周越权矩阵（T3.5）",
        "",
        "本表由 `scripts/permission_matrix.py --write-md` 直接按真实请求结果生成，不是手抄；"
        "格子里的数字是实际返回的状态码。",
        "",
        "| 资源 | 动作 | 接口 | " + " | ".join(ROLE_LABELS[r] for r in ROLES) + " |",
        "|---|---|---|" + "---|" * len(ROLES),
    ]

    grouped = {}
    order = []
    for item in results:
        key = (item["resource"], item["action"], item["method"], item["path"])
        if key not in grouped:
            grouped[key] = {}
            order.append(key)
        grouped[key][item["role"]] = item

    for key in order:
        resource, action, method, path = key
        cells = []
        for role in ROLES:
            item = grouped[key].get(role)
            if not item:
                cells.append("—")
                continue
            mark = "✅" if item["passed"] else "❌"
            cells.append(f"{mark} {item['actual']}")
        lines.append(f"| {resource} | {action} | `{method} {path}` | "
                     + " | ".join(cells) + " |")

    total = len(results)
    passed = sum(1 for item in results if item["passed"])
    denied = [item for item in results if item["write_unchanged"] is not None]
    unchanged = sum(1 for item in denied if item["write_unchanged"])
    lines += [
        "",
        f"合计 **{len(order)} 行 × {len(ROLES)} 角色 = {total} 次请求**，"
        f"符合预期 {passed} 次，不符 {total - passed} 次。",
        "",
        f"其中被拒的写操作 {len(denied)} 次，**{unchanged} 次在请求前后"
        f"任务 / 学习记录 / 勋章行数完全不变**——拒绝不只是拒绝响应。",
        "",
        "读法：✅ = 返回码与期望一致。403 表示角色不允许；404 表示对象不可见"
        "（不泄露存在性）；401 表示缺少内部调度令牌。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="跑三角色越权矩阵")
    parser.add_argument("--password", default=os.getenv("DEMO_PASSWORD"))
    parser.add_argument("--write-md", help="把结果写成 markdown 文件")
    args = parser.parse_args()

    if not args.password:
        raise SystemExit("需要 DEMO_PASSWORD 环境变量或 --password")

    tokens = login_all(args.password)
    class_id, other_class_id = find_class_ids()
    small_class_id = other_class_id
    context = {}
    try:
        results, context = run_matrix(tokens, class_id, other_class_id, small_class_id)
    finally:
        cleanup(tokens, context)

    failures = [item for item in results if not item["passed"]]
    dirty = [item for item in results
             if item["write_unchanged"] is False]
    for item in failures:
        print(f"  FAIL {item['method']} {item['path']} as {item['role']}: "
              f"期望 {item['expected']} 实际 {item['actual']} {item['payload']}")
    for item in dirty:
        print(f"  DIRTY {item['method']} {item['path']} as {item['role']}: "
              f"被拒但写入了数据")

    print(f"矩阵：{len(results)} 次请求，通过 {len(results) - len(failures)}，"
          f"失败 {len(failures)}；被拒写操作行数对账 {sum(1 for i in results if i['write_unchanged']) }")

    if args.write_md:
        target = Path(args.write_md)
        if not target.is_absolute():
            target = ROOT / target
        target.write_text(render_markdown(results), encoding="utf-8")
        print(f"表格已写入 {target}")

    return 0 if not failures and not dirty else 1


if __name__ == "__main__":
    sys.exit(main())

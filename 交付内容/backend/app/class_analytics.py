"""班主任视角的班级汇总，以及小班保护的数据边界（T3.2）。

口径
----
- 班级内**有效学生数**（role='student' 且 is_active=TRUE）< 5 时，整个班级视图
  只回一句「人数不足，暂不展示」，不含任何数字：没有总分钟、没有人均、没有科目构成；
- ≥ 5 人时只给汇总（人数、总分钟、人均、科目构成），**接口里根本没有个人明细这条路径**，
  所以改查询参数、直接打接口也拿不到某个学生的分钟数；
- 有效学生数由 users 表实时统计，前端拿到的 student_count 就是这个数，
  两端取同一口径，不存在"页面按 6 人算、接口按 7 人算"。

权限
----
班主任只能看自己带的班（classes.teacher_id），管理员可看全部，学生一律 403。
"""

import hashlib
import logging
import os
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .analytics_metrics import UTC_PLUS_8, week_window
from .auth import get_current_user
from .database import get_db

router = APIRouter(prefix="/api/classes", tags=["班级统计"])

logger = logging.getLogger("uvicorn.error")

# 少于这个人数就不展示任何数字。需求文档三.5：4 人班不展示个人分钟，≥5 人只给汇总。
PRIVACY_THRESHOLD = 5
SUPPRESSED_MESSAGE = "人数不足，暂不展示"

# 匿名榜编号的服务端盐值：不随请求变化，保证同一学生在榜上始终是同一个编号；
# 盐值不出现在响应里，班主任无法据此把编号反推回学生。
ANONYMIZE_SALT = os.getenv("ANONYMIZE_SALT", "study-time-anonymize-v1")
ANONYMIZED_NAME_TEMPLATE = "学生#{number:04d}"


def _hashed_student_no(student_id: int, attempt: int = 0) -> str:
    seed = f"{ANONYMIZE_SALT}:{attempt}:{student_id}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return ANONYMIZED_NAME_TEMPLATE.format(number=int(digest, 16) % 10000)


def anonymized_names(student_ids: list[int]) -> dict[int, str]:
    """把学生 id 映射成稳定、不可反查的「学生#四位数字」，如 学生#1064。

    规则：
    - 同一 id 在榜上始终得到同一编号（稳定，便于对比本周/上周）；
    - 编号由服务端盐值哈希取模得到，不暴露 users.alias 或 username；
    - 极小概率两个 id 撞号时，后来者换一个 attempt 重算，保证班内编号唯一。
    """
    mapping: dict[int, str] = {}
    used: set[str] = set()
    for student_id in student_ids:
        attempt = 0
        while True:
            name = _hashed_student_no(student_id, attempt)
            if name not in used:
                break
            attempt += 1
        mapping[student_id] = name
        used.add(name)
    return mapping


def _resolve_window(week: str) -> tuple[date, date, date]:
    """返回 (周一, 下周一, 用于展示的周日)。周窗口固定 UTC+8 周一 00:00 起算。"""
    today = datetime.now(UTC_PLUS_8).date()
    start, end = week_window(today)
    if week == "previous":
        start -= timedelta(days=7)
        end -= timedelta(days=7)
    return start, end, end - timedelta(days=1)


def _utc_bounds(start: date, end_exclusive: date) -> tuple[datetime, datetime]:
    start_local = datetime.combine(start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(end_exclusive, time.min, tzinfo=UTC_PLUS_8)
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def _load_class(db: Session, class_id: int) -> dict:
    row = db.execute(
        text("""
            SELECT id, class_name, teacher_id
            FROM classes
            WHERE id = :class_id
        """),
        {"class_id": class_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="班级不存在")
    return dict(row)


def _require_class_access(class_row: dict, user: dict) -> None:
    if user["role"] == "admin":
        return
    if user["role"] != "teacher":
        raise HTTPException(status_code=403, detail="没有访问权限")
    if class_row["teacher_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="只能查看自己带的班级")


def _active_students(db: Session, class_id: int) -> int:
    return int(db.execute(
        text("""
            SELECT COUNT(*)
            FROM users
            WHERE class_id = :class_id AND role = 'student' AND is_active = TRUE
        """),
        {"class_id": class_id},
    ).scalar() or 0)


def _class_totals(db: Session, class_id: int, start: date, end: date) -> dict:
    """只做聚合查询，不取任何单个学生的分钟数。"""
    utc_start, utc_end = _utc_bounds(start, end)
    params = {"class_id": class_id, "utc_start": utc_start, "utc_end": utc_end}

    overall = db.execute(
        text("""
            SELECT COALESCE(SUM(r.minutes), 0) AS minutes,
                   COUNT(*) AS sessions,
                   COUNT(DISTINCT r.student_id) AS active_students
            FROM study_records AS r
            JOIN users AS u ON u.id = r.student_id
            WHERE u.class_id = :class_id
              AND u.role = 'student'
              AND u.is_active = TRUE
              AND r.started_at >= :utc_start
              AND r.started_at < :utc_end
              AND r.minutes > 0
        """),
        params,
    ).mappings().one()

    subjects = db.execute(
        text("""
            SELECT s.id AS subject_id, s.subject_name,
                   COALESCE(SUM(r.minutes), 0) AS minutes
            FROM study_records AS r
            JOIN users AS u ON u.id = r.student_id
            JOIN subjects AS s ON s.id = r.subject_id
            WHERE u.class_id = :class_id
              AND u.role = 'student'
              AND u.is_active = TRUE
              AND r.started_at >= :utc_start
              AND r.started_at < :utc_end
              AND r.minutes > 0
            GROUP BY s.id, s.subject_name
            ORDER BY minutes DESC, s.subject_name
        """),
        params,
    ).mappings().all()

    total_minutes = int(overall["minutes"] or 0)
    subject_items = []
    for row in subjects:
        minutes = int(row["minutes"] or 0)
        subject_items.append({
            "subject_id": int(row["subject_id"]),
            "subject_name": str(row["subject_name"]),
            "minutes": minutes,
            "ratio": round(minutes * 100 / total_minutes, 2) if total_minutes else 0.0,
        })

    return {
        "minutes": total_minutes,
        "sessions": int(overall["sessions"] or 0),
        "active_students": int(overall["active_students"] or 0),
        "subjects": subject_items,
    }


@router.get("")
def my_classes(
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """当前账号可见的班级清单（班主任只列自己带的班，管理员列全部）。"""
    if user["role"] == "student":
        raise HTTPException(status_code=403, detail="没有访问权限")

    try:
        if user["role"] == "admin":
            rows = db.execute(text("""
                SELECT c.id, c.class_name, c.teacher_id,
                       (SELECT COUNT(*) FROM users u
                         WHERE u.class_id = c.id AND u.role = 'student'
                           AND u.is_active = TRUE) AS student_count
                FROM classes AS c
                ORDER BY c.id
            """)).mappings().all()
        else:
            rows = db.execute(text("""
                SELECT c.id, c.class_name, c.teacher_id,
                       (SELECT COUNT(*) FROM users u
                         WHERE u.class_id = c.id AND u.role = 'student'
                           AND u.is_active = TRUE) AS student_count
                FROM classes AS c
                WHERE c.teacher_id = :teacher_id
                ORDER BY c.id
            """), {"teacher_id": user["id"]}).mappings().all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级统计暂不可用")

    return {
        "classes": [
            {
                "class_id": int(row["id"]),
                "class_name": str(row["class_name"]),
                "student_count": int(row["student_count"] or 0),
                "sufficient": int(row["student_count"] or 0) >= PRIVACY_THRESHOLD,
            }
            for row in rows
        ],
        "threshold": PRIVACY_THRESHOLD,
    }


@router.get("/{class_id}/summary")
def class_summary(
    class_id: int,
    week: str = Query(default="current", pattern="^(current|previous)$"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """班级周汇总；< 5 人时整段只回「人数不足，暂不展示」。

    这里故意不定义任何"展开明细"的参数：客户端无论传什么额外查询串，
    都只能拿到与不带参数时完全一样的汇总结果。
    """
    try:
        class_row = _load_class(db, class_id)
        _require_class_access(class_row, user)
        student_count = _active_students(db, class_id)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级统计暂不可用")

    start, end, display_end = _resolve_window(week)
    base = {
        "scope": "class",
        "class_id": int(class_row["id"]),
        "class_name": str(class_row["class_name"]),
        "week": {
            "kind": week,
            "start_date": start.isoformat(),
            "end_date": display_end.isoformat(),
            "timezone": "UTC+08:00",
        },
        "privacy": {
            "threshold": PRIVACY_THRESHOLD,
            "student_count": student_count,
            "detail_available": False,
            "reason": "接口只提供班级汇总，不提供任何个人分钟明细",
        },
    }

    if student_count < PRIVACY_THRESHOLD:
        logger.info(
            "班级汇总被小班保护拦截 class=%s students=%s threshold=%s",
            class_id, student_count, PRIVACY_THRESHOLD,
        )
        return {
            **base,
            "suppressed": True,
            "message": SUPPRESSED_MESSAGE,
            "totals": None,
            "subjects": [],
        }

    try:
        totals = _class_totals(db, class_id, start, end)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级统计暂不可用")

    return {
        **base,
        "suppressed": False,
        "message": None,
        "totals": {
            "minutes": totals["minutes"],
            "sessions": totals["sessions"],
            "active_students": totals["active_students"],
            # 人均按"班级有效学生数"算，与 student_count 同一分母
            "avg_minutes_per_student": round(totals["minutes"] / student_count, 1),
        },
        "subjects": totals["subjects"],
    }


@router.get("/{class_id}/leaderboard")
def class_leaderboard(
    class_id: int,
    week: str = Query(default="current", pattern="^(current|previous)$"),
    limit: int = Query(default=10, ge=1, le=20),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """匿名时长榜：只有编号化名与本周分钟，没有 id、没有姓名、没有科目明细。

    化名不再直接取 users.alias（那会暴露「demo6_alias01」这种可识别到个人的名字），
    改为服务端按学生 id 哈希生成的「学生#四位数字」：同一学生编号稳定、不可反查，
    班内唯一；4 人班同样整段静默。
    """
    try:
        class_row = _load_class(db, class_id)
        _require_class_access(class_row, user)
        student_count = _active_students(db, class_id)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级统计暂不可用")

    start, end, display_end = _resolve_window(week)
    base = {
        "scope": "class",
        "class_id": int(class_row["id"]),
        "class_name": str(class_row["class_name"]),
        "week": {
            "kind": week,
            "start_date": start.isoformat(),
            "end_date": display_end.isoformat(),
            "timezone": "UTC+08:00",
        },
        "privacy": {
            "threshold": PRIVACY_THRESHOLD,
            "student_count": student_count,
            "anonymized": True,
            "reason": "榜单只含化名与本周分钟，不含姓名、学号与科目明细",
        },
    }

    if student_count < PRIVACY_THRESHOLD:
        return {
            **base,
            "suppressed": True,
            "message": SUPPRESSED_MESSAGE,
            "entries": [],
        }

    utc_start, utc_end = _utc_bounds(start, end)
    try:
        rows = db.execute(
            text("""
                SELECT u.id AS student_id, COALESCE(SUM(r.minutes), 0) AS minutes
                FROM study_records AS r
                JOIN users AS u ON u.id = r.student_id
                WHERE u.class_id = :class_id
                  AND u.role = 'student'
                  AND u.is_active = TRUE
                  AND r.started_at >= :utc_start
                  AND r.started_at < :utc_end
                  AND r.minutes > 0
                GROUP BY u.id
                HAVING minutes > 0
                ORDER BY minutes DESC, u.id ASC
                LIMIT :limit
            """),
            {
                "class_id": class_id,
                "utc_start": utc_start,
                "utc_end": utc_end,
                "limit": limit,
            },
        ).mappings().all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级统计暂不可用")

    names = anonymized_names([int(row["student_id"]) for row in rows])

    return {
        **base,
        "suppressed": False,
        "message": None,
        "entries": [
            {
                "rank": index + 1,
                "alias": names[int(row["student_id"])],
                "minutes": int(row["minutes"]),
            }
            for index, row in enumerate(rows)
        ],
    }


@router.get("/{class_id}/students")
def class_students(
    class_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """班级学生名单：只含姓名与账号状态，不含任何学习数据。

    与匿名榜互不冲突：
    - 名单用于班级管理（老师需要知道自己班上有谁），不含分钟数、记录数或趋势；
    - 匿名榜只含编号与本周分钟，两者查询之间没有可拼接的字段；
    - 小班保护限制的是「个人分钟数展示」，不是名单本身，因此 4 人班也可看名单。
    """
    try:
        class_row = _load_class(db, class_id)
        _require_class_access(class_row, user)
        rows = db.execute(
            text("""
                SELECT username, alias, is_active
                FROM users
                WHERE class_id = :class_id AND role = 'student'
                ORDER BY is_active DESC, username ASC
            """),
            {"class_id": class_id},
        ).mappings().all()
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="班级名单暂不可用")

    return {
        "scope": "class",
        "class_id": int(class_row["id"]),
        "class_name": str(class_row["class_name"]),
        "privacy": {
            "contains_study_data": False,
            "reason": "名单只含姓名与账号状态，不含任何分钟数或个人记录",
        },
        "count": len(rows),
        "students": [
            {
                "username": str(row["username"]),
                "alias": str(row["alias"] or row["username"]),
                "active": bool(row["is_active"]),
            }
            for row in rows
        ],
    }

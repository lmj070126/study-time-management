"""连续学习勋章：判定与颁发。

本阶段只做"判定 + 颁发"（手工触发）。定时触发与整点调度属于第 3 周 T3.1。
重复颁发由 user_badges 的唯一键 (student_id, badge_rule_id, streak_start_date)
兜底，因此并发触发也只会留下一条记录。
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .analytics_metrics import UTC_PLUS_8, badge_decision, current_streak
from .auth import require_role
from .database import get_db

router = APIRouter(prefix="/api/badges", tags=["学习勋章"])

BADGE_CODE = "streak_7d"


def _load_rule(db: Session) -> dict:
    row = db.execute(
        text("""
            SELECT id, badge_code, badge_name, required_days
            FROM badge_rules
            WHERE badge_code = :code AND enabled = TRUE
        """),
        {"code": BADGE_CODE},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=409, detail="勋章规则未启用")
    return dict(row)


def _recorded_days(db: Session, student_id: int) -> list[date]:
    """该学生在 UTC+8 有学习记录的本地日期，倒序。"""
    return list(
        db.execute(
            text("""
                SELECT DISTINCT DATE(DATE_ADD(started_at, INTERVAL 8 HOUR)) AS local_day
                FROM study_records
                WHERE student_id = :uid
                ORDER BY local_day DESC
            """),
            {"uid": student_id},
        ).scalars().all()
    )


def _awarded_starts(db: Session, student_id: int, rule_id: int) -> list[date]:
    return list(
        db.execute(
            text("""
                SELECT streak_start_date
                FROM user_badges
                WHERE student_id = :uid AND badge_rule_id = :rid
            """),
            {"uid": student_id, "rid": rule_id},
        ).scalars().all()
    )


@router.post("/evaluate")
def evaluate_badge(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """按当前连续天数判定是否颁发；重复调用只返回既有结果，不再新增。"""
    uid = user["id"]
    today = datetime.now(UTC_PLUS_8).date()

    try:
        rule = _load_rule(db)
        decision = badge_decision(
            recorded_dates=_recorded_days(db, uid),
            today_local=today,
            awarded_start_dates=_awarded_starts(db, uid, rule["id"]),
            required_days=rule["required_days"],
        )

        created = False
        if decision["should_insert"]:
            # 唯一键冲突时不报错也不重复写入，并发触发只会成功一次。
            result = db.execute(
                text("""
                    INSERT INTO user_badges
                        (student_id, badge_rule_id, streak_start_date, streak_end_date)
                    VALUES (:uid, :rid, :start, :today)
                    ON DUPLICATE KEY UPDATE id = id
                """),
                {
                    "uid": uid,
                    "rid": rule["id"],
                    "start": decision["streak_start_date"],
                    "today": today,
                },
            )
            created = result.rowcount == 1
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="勋章判定暂时不可用")

    return {
        "awarded": created,
        "badge_code": rule["badge_code"],
        "badge_name": rule["badge_name"],
        "streak_days": decision["streak_days"],
        "required_days": rule["required_days"],
        "streak_start_date": (
            decision["streak_start_date"].isoformat()
            if decision["streak_start_date"]
            else None
        ),
        "today": today.isoformat(),
    }


@router.get("")
def my_badges(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """已获得的勋章列表 + 当前连续进度。"""
    uid = user["id"]
    try:
        rule = _load_rule(db)
        awarded = db.execute(
            text("""
                SELECT b.badge_code, b.badge_name,
                       ub.streak_start_date, ub.streak_end_date, ub.awarded_at
                FROM user_badges AS ub
                JOIN badge_rules AS b ON b.id = ub.badge_rule_id
                WHERE ub.student_id = :uid
                ORDER BY ub.awarded_at DESC, ub.id DESC
            """),
            {"uid": uid},
        ).mappings().all()
        days = _recorded_days(db, uid)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="勋章信息暂时不可用")

    streak_days, streak_start = current_streak(days, datetime.now(UTC_PLUS_8).date())

    return {
        "badges": [
            {
                "badge_code": row["badge_code"],
                "badge_name": row["badge_name"],
                "streak_start_date": row["streak_start_date"].isoformat(),
                "streak_end_date": row["streak_end_date"].isoformat(),
                "awarded_at": row["awarded_at"].isoformat(),
            }
            for row in awarded
        ],
        "progress": {
            "badge_code": rule["badge_code"],
            "streak_days": streak_days,
            "required_days": rule["required_days"],
            "streak_start_date": streak_start.isoformat() if streak_start else None,
        },
    }

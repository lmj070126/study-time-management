"""180 分钟休息提醒。

判定只看两件事：当日（UTC+8）累计分钟是否跨过阈值，以及服务端是否已有当天标记。
"只提示一次"靠 daily_reminders 的唯一键 (student_id, study_date, reminder_type)，
不依赖内存变量或前端去重。
"""

from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from .analytics_metrics import UTC_PLUS_8, reminder_decision
from .auth import require_role
from .database import get_db

router = APIRouter(prefix="/api/reminders", tags=["休息提醒"])

BREAK_THRESHOLD_MINUTES = 180
REMINDER_TYPE = "break_180"
MYSQL_DUPLICATE_ENTRY = 1062


def _is_duplicate_key(exc: IntegrityError) -> bool:
    """只把"唯一键冲突"当作"已被别人写过"，其他完整性错误继续上抛。"""
    args = getattr(getattr(exc, "orig", None), "args", ())
    return bool(args) and args[0] == MYSQL_DUPLICATE_ENTRY


def _today_bounds() -> tuple[datetime, datetime]:
    """今天（UTC+8）对应的 UTC 起止时间，用于命中 started_at 索引。"""
    today = datetime.now(UTC_PLUS_8).date()
    start_local = datetime.combine(today, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(today + timedelta(days=1), time.min, tzinfo=UTC_PLUS_8)
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def _minutes_today(db: Session, student_id: int) -> int:
    utc_start, utc_end = _today_bounds()
    return int(
        db.execute(
            text("""
                SELECT COALESCE(SUM(minutes), 0)
                FROM study_records
                WHERE student_id = :uid
                  AND started_at >= :utc_start
                  AND started_at < :utc_end
            """),
            {"uid": student_id, "utc_start": utc_start, "utc_end": utc_end},
        ).scalar_one()
    )


def _has_mark(db: Session, student_id: int) -> bool:
    today = datetime.now(UTC_PLUS_8).date()
    row = db.execute(
        text("""
            SELECT 1 FROM daily_reminders
            WHERE student_id = :uid AND study_date = :day AND reminder_type = :rtype
        """),
        {"uid": student_id, "day": today, "rtype": REMINDER_TYPE},
    ).first()
    return row is not None


@router.post("/break-check")
def check_break_reminder(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """记录后触发一次检查：跨过阈值且当天没提示过，就标记并返回提示。

    重复或并发调用只会成功标记一次，其余返回 should_remind=false。
    """
    uid = user["id"]
    today = datetime.now(UTC_PLUS_8).date()

    try:
        minutes = _minutes_today(db, uid)
        already = _has_mark(db, uid)
        due = reminder_decision(
            minutes_today=minutes,
            already_reminded=already,
            threshold=BREAK_THRESHOLD_MINUTES,
        )

        created = False
        insert_attempted = False
        if due:
            insert_attempted = True
            # 判定"本次是否真的写入了标记"不能看 rowcount：
            # MySQL 的 INSERT ... ON DUPLICATE KEY UPDATE 在命中重复且值不变的
            # 情况下返回 0，但 SQLAlchemy 连接默认带 CLIENT_FOUND_ROWS，
            # 此时会返回 1（匹配行数），并发请求会被误判成"首次提示"。
            # 改为直接捕获唯一键冲突：插入成功才叫首次提示，冲突就是对端已写。
            try:
                with db.begin_nested():
                    db.execute(
                        text("""
                            INSERT INTO daily_reminders
                                (student_id, study_date, reminder_type)
                            VALUES (:uid, :day, :rtype)
                        """),
                        {"uid": uid, "day": today, "rtype": REMINDER_TYPE},
                    )
                created = True
            except IntegrityError as exc:
                if not _is_duplicate_key(exc):
                    raise
                created = False
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="休息提醒暂时不可用")

    # 并发竞争失败的请求没有新建行（created=False），但插入命中唯一键说明
    # 当天标记已被另一个并发请求写入，同样视为"已提醒"，避免返回 already=false。
    reminded = already or created or (insert_attempted and not created)

    return {
        "should_remind": created,
        "minutes_today": minutes,
        "threshold_minutes": BREAK_THRESHOLD_MINUTES,
        "reminder_type": REMINDER_TYPE,
        "already_reminded": reminded,
        "today": today.isoformat(),
    }


@router.get("/today")
def today_status(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """只读状态：今日累计分钟、是否已提示、距阈值还差多少。"""
    uid = user["id"]
    today = datetime.now(UTC_PLUS_8).date()
    try:
        minutes = _minutes_today(db, uid)
        already = _has_mark(db, uid)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="休息提醒暂时不可用")

    return {
        "today": today.isoformat(),
        "minutes_today": minutes,
        "threshold_minutes": BREAK_THRESHOLD_MINUTES,
        "already_reminded": already,
        "remaining_minutes": max(0, BREAK_THRESHOLD_MINUTES - minutes),
    }

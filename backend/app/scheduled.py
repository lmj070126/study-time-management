"""内部调度入口：连续 7 日扫描（T3.1）。

分工
----
- 云函数②（study-time-daily-scan）负责判定：给一批「学生 + 有记录的本地日期」
  算出连续天数、是否该颁、以及幂等用的 scan_id 与 digest；
- 本模块负责取数与落库：按 UTC+8 自然日取窗口内的记录，调云端拿判定，
  再按 user_badges 的唯一键 (student_id, badge_rule_id, streak_start_date)
  写入，重复触发只会命中 ON DUPLICATE KEY UPDATE。

为什么不用 `require_role`
------------------------
这是机器对机器的入口：云端定时触发器、本机计划任务、运维手工回放都走它，
用共享令牌（SCHEDULE_TOKEN）而不是 JWT；令牌缺失或过短时直接 503，
宁可入口不可用，也不留一个无鉴权的写接口。
"""

import hmac
import logging
import os
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .analytics_metrics import UTC_PLUS_8
from .badges import load_rule
from .cloud_client import CloudUnavailable, invoke_daily_scan
from .database import get_db

router = APIRouter(prefix="/api/internal", tags=["内部调度"])

logger = logging.getLogger("uvicorn.error")

WINDOW_DAYS = 7
MIN_TOKEN_LENGTH = 16


class ScanRequest(BaseModel):
    trigger: str = Field(default="manual", pattern="^(timer|manual)$")
    as_of: str | None = None
    dry_run: bool = False


def require_schedule_token(
    x_schedule_token: str | None = Header(default=None, alias="X-Schedule-Token"),
) -> None:
    expected = os.getenv("SCHEDULE_TOKEN")
    if not expected or len(expected) < MIN_TOKEN_LENGTH:
        raise HTTPException(status_code=503, detail="调度入口未配置")
    if not x_schedule_token or not hmac.compare_digest(x_schedule_token, expected):
        raise HTTPException(status_code=401, detail="调度令牌无效")


def _resolve_as_of(raw: str | None) -> date:
    if not raw:
        return datetime.now(UTC_PLUS_8).date()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail="as_of 需为 YYYY-MM-DD")


def _utc_bounds(start: date, end_exclusive: date) -> tuple[datetime, datetime]:
    """把 UTC+8 的日期窗口换成数据库里的 UTC DATETIME 边界。"""
    start_local = datetime.combine(start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(end_exclusive, time.min, tzinfo=UTC_PLUS_8)
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def _collect(db: Session, as_of: date, rule_id: int, window_days: int = WINDOW_DAYS):
    """取每个学生的「有记录日期」与已颁过的连续起点。

    日期边界（T3.1 修复）：**不设 7 天下界**，把 as_of 及以前的全部记录日都给云函数。
    早期版本只取最近 7 天，导致两种错误：
      1) 连续超过 7 天时，云函数算出的起点每天后移一天，同一段连续被反复颁发；
      2) 管理员把门槛改到 7 天以上（最高 365）时永远判不达标。
    上界仍卡在 as_of 当天结束（UTC+8），保证未来的记录不会混进来。
    """
    start = as_of - timedelta(days=window_days - 1)
    _, utc_end = _utc_bounds(start, as_of + timedelta(days=1))

    students = db.execute(
        text("""
            SELECT id
            FROM users
            WHERE role = 'student' AND is_active = TRUE
            ORDER BY id
        """)
    ).scalars().all()

    rows = db.execute(
        text("""
            SELECT student_id,
                   DATE(DATE_ADD(started_at, INTERVAL 8 HOUR)) AS local_day
            FROM study_records
            WHERE started_at < :utc_end
              AND minutes > 0
            GROUP BY student_id, local_day
            ORDER BY student_id, local_day
        """),
        {"utc_end": utc_end},
    ).mappings().all()

    days_by_student: dict[int, list[str]] = {int(sid): [] for sid in students}
    for row in rows:
        key = int(row["student_id"])
        if key in days_by_student:
            days_by_student[key].append(str(row["local_day"]))

    awarded_rows = db.execute(
        text("""
            SELECT student_id, streak_start_date
            FROM user_badges
            WHERE badge_rule_id = :rule_id
        """),
        {"rule_id": rule_id},
    ).mappings().all()
    awarded_by_student: dict[int, list[str]] = {}
    for row in awarded_rows:
        awarded_by_student.setdefault(int(row["student_id"]), []).append(
            str(row["streak_start_date"])
        )

    records = [
        {"student_key": str(sid), "recorded_dates": days}
        for sid, days in days_by_student.items()
    ]
    awarded = {str(sid): starts for sid, starts in awarded_by_student.items()}
    return start, records, awarded


def _persist(db: Session, decisions: list[dict], rule_id: int, as_of: date) -> tuple[int, int]:
    """只写 action == "award" 的行。

    返回 (真正插入数, 并发冲突被忽略数)。action == "skip_existing" 的判定是云端
    已经给出"旧勋章"，由 run_scan 统一从 decisions 里数一次，这里**不再**计它，
    否则同一批 skip_existing 会被「云端判定 + 落库」各数一遍、翻倍。
    """
    inserted = 0
    ignored = 0
    for item in decisions:
        if item.get("action") != "award":
            continue
        result = db.execute(
            text("""
                INSERT IGNORE INTO user_badges
                    (student_id, badge_rule_id, streak_start_date, streak_end_date)
                VALUES (:uid, :rid, :start, :end)
            """),
            {
                "uid": int(item["student_key"]),
                "rid": rule_id,
                "start": item["streak_start_date"],
                "end": as_of,
            },
        )
        # INSERT IGNORE 的 rowcount 语义明确：1=真正插入，0=唯一键已存在被忽略。
        # 早期版本用 ON DUPLICATE KEY UPDATE id = id，并发下 MySQL 对"更新为相同值"
        # 的 affected-rows 不稳定（实测两个并发请求都报 1，虽然库里只有一条），
        # 会让 summary.inserted 虚报，故改为 INSERT IGNORE。
        if result.rowcount == 1:
            inserted += 1
        else:
            ignored += 1
    return inserted, ignored


def run_scan(
    db: Session,
    trigger: str = "manual",
    as_of_raw: str | None = None,
    dry_run: bool = False,
) -> dict:
    """执行一次连续 7 日扫描：云端判定 → 后端落库（幂等）。

    调度入口与「管理员修改勋章规则后的补发」都走这里，
    保证手工/定时/改规则三种触发方式的判定与落库逻辑完全一致。
    """
    as_of = _resolve_as_of(as_of_raw)

    try:
        rule = load_rule(db)
        window_days = max(WINDOW_DAYS, int(rule["required_days"]))
        start, records, awarded = _collect(db, as_of, rule["id"], window_days)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="扫描暂不可用")

    try:
        cloud = invoke_daily_scan(
            records=records,
            awarded_start_dates=awarded,
            as_of=as_of.isoformat(),
            required_days=rule["required_days"],
            trigger=trigger,
        )
    except CloudUnavailable as exc:
        logger.warning("连续扫描云函数不可用 trigger=%s reason=%s", trigger, exc)
        raise HTTPException(status_code=503, detail="扫描暂不可用") from exc

    decisions = cloud["core"]["decisions"]
    inserted = 0
    # 云端判定的"已颁过、跳过"只在这里数一次；_persist 只回传并发下被唯一键忽略的条数
    skipped = sum(1 for item in decisions if item.get("action") == "skip_existing")

    if not dry_run:
        try:
            inserted, ignored = _persist(db, decisions, rule["id"], as_of)
            skipped += ignored
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(status_code=503, detail="扫描暂不可用")

    logger.info(
        "连续扫描 trigger=%s scan_id=%s 学生=%d 应颁=%d 新增=%d 跳过=%d 窗口=%s",
        trigger, cloud["scan_id"], len(records),
        cloud["summary"]["to_award"], inserted, skipped, start.isoformat(),
    )

    return {
        "state": "ok",
        "source": "cloud",
        "trigger": trigger,
        "dry_run": dry_run,
        "scan_id": cloud["scan_id"],
        "digest": cloud["digest"],
        "as_of": as_of.isoformat(),
        "window": {
            "start_date": start.isoformat(),
            "end_date": as_of.isoformat(),
            "days": window_days,
            "timezone": "UTC+08:00",
        },
        "required_days": rule["required_days"],
        "badge_code": rule["badge_code"],
        "summary": {
            "students": len(records),
            "eligible": cloud["summary"]["eligible"],
            "inserted": inserted,
            "skipped_existing": skipped,
        },
        "cloud_elapsed_ms": cloud.get("elapsed_ms"),
    }


@router.post("/badges/scan")
def scan_badges(
    payload: ScanRequest | None = None,
    _: None = Depends(require_schedule_token),
    db: Session = Depends(get_db),
):
    """内部调度入口：执行一次连续 7 日扫描（定时器/手工回放共用）。"""
    payload = payload or ScanRequest()
    return run_scan(db, payload.trigger, payload.as_of, payload.dry_run)

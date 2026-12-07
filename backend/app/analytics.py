"""Student-only analytics sourced from recorded, completed study sessions."""

import logging
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .analytics_metrics import (
    UTC_PLUS_8,
    build_forecast,
    build_overview,
    build_weekly_report,
    subject_totals,
    week_window,
)
from .auth import require_role
from .cloud_client import CloudUnavailable, invoke_subject_ratio
from .database import get_db

router = APIRouter(prefix="/api/analytics", tags=["学习数据分析"])

logger = logging.getLogger("uvicorn.error")


class Period(BaseModel):
    timezone: str
    start_date: str
    end_date: str


class Summary(BaseModel):
    today_minutes: int = Field(ge=0)
    week_minutes: int = Field(ge=0)
    week_sessions: int = Field(ge=0)
    week_avg_rating: float | None = Field(default=None, ge=1, le=5)
    streak_days: int = Field(ge=0)
    task_total: int = Field(ge=0)
    task_done: int = Field(ge=0)
    task_completion_rate: float = Field(ge=0, le=100)


class DailyItem(BaseModel):
    date: str
    minutes: int = Field(ge=0)
    sessions: int = Field(ge=0)
    average_rating: float | None = Field(default=None, ge=1, le=5)


class SubjectItem(BaseModel):
    subject_id: int
    subject_name: str
    minutes: int = Field(ge=0)
    sessions: int = Field(ge=0)


class AnalyticsOverview(BaseModel):
    period: Period
    summary: Summary
    daily: list[DailyItem]
    subjects: list[SubjectItem]


@router.get("/overview", response_model=AnalyticsOverview)
def overview(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """Last 7 UTC+8 calendar days, including today, for the logged-in student.

    MySQL study_records.started_at is stored as UTC DATETIME. Use index-friendly
    UTC boundaries so local day aggregation is correct around midnight.
    """
    today = datetime.now(UTC_PLUS_8).date()
    start = today - timedelta(days=6)
    start_local = datetime.combine(start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(today + timedelta(days=1), time.min, tzinfo=UTC_PLUS_8)
    utc_start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    uid = user["id"]

    try:
        weekly_records = db.execute(
            text("""
                SELECT r.subject_id, s.subject_name,
                       r.started_at, r.minutes, r.rating
                FROM study_records AS r
                JOIN subjects AS s ON s.id = r.subject_id
                WHERE r.student_id = :uid
                  AND r.started_at >= :utc_start
                  AND r.started_at < :utc_end
                ORDER BY r.started_at, r.id
            """),
            {"uid": uid, "utc_start": utc_start, "utc_end": utc_end},
        ).mappings().all()

        # One local study date per day; study_records cannot contain duplicate
        # records for the same focus session (database uniqueness constraint).
        history_days = db.execute(
            text("""
                SELECT DISTINCT DATE(DATE_ADD(started_at, INTERVAL 8 HOUR))
                                AS local_day
                FROM study_records
                WHERE student_id = :uid
            """),
            {"uid": uid},
        ).scalars().all()

        task_counts = db.execute(
            text("""
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN status = 'done'
                               THEN 1 ELSE 0 END), 0) AS completed
                FROM tasks
                WHERE student_id = :uid
                  AND status <> 'cancelled'
            """),
            {"uid": uid},
        ).mappings().one()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="学习统计暂时不可用") from exc

    return build_overview(
        today_local=today,
        weekly_records=weekly_records,
        history_days=history_days,
        task_total=task_counts["total"],
        task_done=task_counts["completed"],
    )


@router.get("/weekly-report")
def weekly_report(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """本周与上周的本人分钟对比（周报页雏形，第 2 周 T2.5）。

    周窗口为 Asia/Shanghai 周一 00:00 起算，查询只带当前登录学生的 id，
    因此同班其他学生的记录不可能进入结果。
    """
    today = datetime.now(UTC_PLUS_8).date()
    current_start, current_end = week_window(today)
    previous_start = current_start - timedelta(days=7)

    start_local = datetime.combine(previous_start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(current_end, time.min, tzinfo=UTC_PLUS_8)
    utc_start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    uid = user["id"]

    try:
        rows = db.execute(
            text("""
                SELECT r.student_id, r.subject_id, r.started_at, r.minutes
                FROM study_records AS r
                WHERE r.student_id = :uid
                  AND r.started_at >= :utc_start
                  AND r.started_at < :utc_end
                ORDER BY r.started_at, r.id
            """),
            {"uid": uid, "utc_start": utc_start, "utc_end": utc_end},
        ).mappings().all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="周报暂不可用") from exc

    report = build_weekly_report(
        today_local=today,
        current_records=rows,
        previous_records=rows,
    )
    report["scope"] = "self"
    return report


@router.get("/forecast")
def forecast(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """下周预估（T4.1）：最近 4 个已结束完整周的平均分钟，四舍五入取整。

    只取完整周，本周（进行中）的分钟不参与；较上周差值 = 预估 − 最近完整周。
    查询范围多带一个本周窗口，仅用于把「本周不计入」的证据返回给页面，
    计算本身由 build_forecast 的周窗口决定。只查当前登录学生本人记录。
    """
    today = datetime.now(UTC_PLUS_8).date()
    current_start, current_end = week_window(today)
    weeks = 4
    start = current_start - timedelta(days=7 * weeks)

    start_local = datetime.combine(start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(current_end, time.min, tzinfo=UTC_PLUS_8)
    utc_start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    uid = user["id"]

    try:
        rows = db.execute(
            text("""
                SELECT r.student_id, r.subject_id, r.started_at, r.minutes
                FROM study_records AS r
                WHERE r.student_id = :uid
                  AND r.started_at >= :utc_start
                  AND r.started_at < :utc_end
                ORDER BY r.started_at, r.id
            """),
            {"uid": uid, "utc_start": utc_start, "utc_end": utc_end},
        ).mappings().all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="预估暂不可用") from exc

    result = build_forecast(today_local=today, records=rows, weeks=weeks)
    result["scope"] = "self"
    return result


def _warn_if_mismatch(student_id: int, cloud_subjects: list, local_subjects: list) -> None:
    """云端与本地按同一规则各算一份，差异只报警、不替换展示结果。"""
    cloud_minutes = {
        int(item["subject_id"]): int(item["minutes"]) for item in cloud_subjects
    }
    local_minutes = {
        int(item["subject_id"]): int(item["minutes"]) for item in local_subjects
    }
    if cloud_minutes != local_minutes:
        logger.error(
            "科目占比云端与本地不一致 student=%s cloud=%s local=%s",
            student_id,
            cloud_minutes,
            local_minutes,
        )


@router.get("/subject-ratio")
def subject_ratio(
    user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """科目时长占比由云函数计算；云端不可用时只返回降级提示。

    本地同样算一份仅用于比对报警，绝不在云端失败时顶替展示。
    """
    today = datetime.now(UTC_PLUS_8).date()
    start = today - timedelta(days=6)
    start_local = datetime.combine(start, time.min, tzinfo=UTC_PLUS_8)
    end_local = datetime.combine(today + timedelta(days=1), time.min, tzinfo=UTC_PLUS_8)
    utc_start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    uid = user["id"]

    try:
        rows = db.execute(
            text("""
                SELECT r.subject_id, s.subject_name, r.minutes
                FROM study_records AS r
                JOIN subjects AS s ON s.id = r.subject_id
                WHERE r.student_id = :uid
                  AND r.started_at >= :utc_start
                  AND r.started_at < :utc_end
                ORDER BY r.started_at, r.id
            """),
            {"uid": uid, "utc_start": utc_start, "utc_end": utc_end},
        ).mappings().all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="统计暂不可用") from exc

    local_subjects = subject_totals(rows)
    payload = [
        {
            "subject_id": item["subject_id"],
            "subject_name": item["subject_name"],
            "minutes": item["minutes"],
        }
        for item in local_subjects
    ]

    try:
        cloud = invoke_subject_ratio(uid, payload)
    except CloudUnavailable as exc:
        logger.warning("科目占比云函数不可用 student=%s reason=%s", uid, exc)
        raise HTTPException(status_code=503, detail="统计暂不可用") from exc

    _warn_if_mismatch(uid, cloud["subjects"], local_subjects)

    return {
        "source": "cloud",
        "period": {
            "timezone": "UTC+08:00",
            "start_date": start.isoformat(),
            "end_date": today.isoformat(),
        },
        "total_minutes": cloud["total_minutes"],
        "subjects": cloud["subjects"],
    }

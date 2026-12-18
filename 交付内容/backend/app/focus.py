"""Focus sessions and completed study records for Study Time Management.

Time is authoritative on MySQL (UTC_TIMESTAMP(6)); no client supplied duration.
One completed record per session is enforced in the database and by row locking.
"""

import math
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .auth import require_role
from .database import get_db

router = APIRouter(prefix="/api/focus", tags=["Focus sessions"])


def _demo_mode_enabled() -> bool:
    """Extra gate: public clients cannot enable demo mode with JSON alone."""
    return os.getenv("FOCUS_DEMO_MODE", "false").strip().lower() in {
        "1", "true", "yes", "on",
    }


class StartFocusRequest(BaseModel):
    task_id: int = Field(gt=0)
    planned_minutes: int = Field(default=25, ge=1, le=120)
    # 0 表示「本次专注后不设休息」（自定义时长模式）；推荐模式传 5。
    rest_minutes: int = Field(default=5, ge=0, le=60)
    # 演示模式只模拟流程，不生成学习记录；后端默认禁用。
    test_mode: bool = False


class CompleteFocusRequest(BaseModel):
    rating: int = Field(ge=1, le=5)


def _own_session(db: Session, session_id: int, student_id: int):
    """Get and lock session, enforcing resource ownership (404 on mismatch)."""
    row = db.execute(
        text("""
            SELECT f.id, f.student_id, f.task_id, f.started_at,
                   f.ended_at, f.planned_minutes, f.rest_minutes,
                   f.status, f.is_test, t.subject_id
            FROM focus_sessions AS f
            JOIN tasks AS t ON t.id = f.task_id
            WHERE f.id = :session_id
              AND f.student_id = :student_id
              AND t.student_id = :student_id
            FOR UPDATE
        """),
        {"session_id": session_id, "student_id": student_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Session not found or inaccessible")
    return row


def _record(db: Session, session_id: int, student_id: int):
    """Read the completed record with a locking read.

    The plain SELECT here would use the transaction's REPEATABLE-READ snapshot,
    which can predate a concurrent completion by another request. A locking read
    is a current read, so a double-click sees the record the first call wrote
    instead of reporting "completed session is missing its record".
    """
    row = db.execute(
        text("""
            SELECT id, focus_session_id, minutes, rating, started_at, ended_at
            FROM study_records
            WHERE focus_session_id = :session_id AND student_id = :student_id
            FOR UPDATE
        """),
        {"session_id": session_id, "student_id": student_id},
    ).mappings().first()
    return dict(row) if row else None


@router.post("/start", status_code=201)
def start_focus(
    data: StartFocusRequest,
    db: Session = Depends(get_db),
    user=Depends(require_role("student")),
):
    uid = user["id"]
    if data.test_mode and not _demo_mode_enabled():
        raise HTTPException(status_code=403, detail="演示模式未启用")
    try:
        # Serialize starts for the same student across concurrent requests.
        db.execute(
            text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
            {"uid": uid},
        ).one()
        active = db.execute(
            text("""
                SELECT id FROM focus_sessions
                WHERE student_id = :uid
                  AND status IN ('pending', 'running', 'paused')
                LIMIT 1
            """),
            {"uid": uid},
        ).scalar_one_or_none()
        if active is not None:
            raise HTTPException(
                status_code=409,
                detail=f"An active session already exists: {active}",
            )
        task = db.execute(
            text("""
                SELECT id FROM tasks
                WHERE id = :task_id AND student_id = :uid
                  AND status IN ('todo', 'in_progress')
                FOR UPDATE
            """),
            {"task_id": data.task_id, "uid": uid},
        ).scalar_one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found or unavailable")

        result = db.execute(
            text("""
                INSERT INTO focus_sessions
                    (student_id, task_id, planned_minutes, rest_minutes,
                     is_test, started_at, status)
                VALUES
                    (:uid, :task_id, :planned_minutes, :rest_minutes,
                     :is_test, UTC_TIMESTAMP(6), 'running')
            """),
            {
                "uid": uid,
                "task_id": data.task_id,
                "planned_minutes": data.planned_minutes,
                "rest_minutes": data.rest_minutes,
                "is_test": 1 if data.test_mode else 0,
            },
        )
        session_id = result.lastrowid
        db.execute(
            text("""
                UPDATE tasks SET status = 'in_progress'
                WHERE id = :task_id AND student_id = :uid AND status = 'todo'
            """),
            {"task_id": data.task_id, "uid": uid},
        )
        db.commit()
        return {
            "session_id": session_id,
            "task_id": data.task_id,
            "planned_minutes": data.planned_minutes,
            "rest_minutes": data.rest_minutes,
            "is_test": data.test_mode,
            "status": "running",
        }
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Unable to start session")


@router.post("/{session_id}/complete")
def complete_focus(
    session_id: int,
    data: CompleteFocusRequest,
    db: Session = Depends(get_db),
    user=Depends(require_role("student")),
):
    uid = user["id"]
    try:
        session = _own_session(db, session_id, uid)
        if session["status"] == "completed":
            if session["is_test"]:
                # A demo session deliberately has no study_records entry.
                db.rollback()
                return {
                    "focus_session_id": session_id,
                    "minutes": 0,
                    "is_test": True,
                    "status": "completed",
                    "already_completed": True,
                }
            previous = _record(db, session_id, uid)
            if previous is None:
                raise HTTPException(status_code=409, detail="Completed session is missing its record")
            db.rollback()  # Release FOR UPDATE lock; no mutation on retry.
            return {**previous, "status": "completed", "already_completed": True}
        if session["status"] != "running" or session["started_at"] is None:
            raise HTTPException(status_code=409, detail="Session is not running")

        # Both timestamps are MySQL UTC DATETIME values; never trust client time.
        now = db.execute(text("SELECT UTC_TIMESTAMP(6)")).scalar_one()
        elapsed_seconds = (now - session["started_at"]).total_seconds()
        # 测试模式 10 秒即可完成；正常模式按计划分钟数校验
        required_seconds = 10 if session["is_test"] else session["planned_minutes"] * 60
        if elapsed_seconds < required_seconds:
            remaining = math.ceil(required_seconds - elapsed_seconds)
            raise HTTPException(
                status_code=409,
                detail=f"Focus time not reached; {remaining} seconds remaining",
            )
        # In demo mode, finish only the session; do not create a study record.
        # Demo minutes must never contribute to analytics, badges, or reminders.
        if session["is_test"]:
            db.execute(
                text("""
                    UPDATE focus_sessions
                    SET status = 'completed', ended_at = :ended_at
                    WHERE id = :session_id AND student_id = :uid AND status = 'running'
                """),
                {"ended_at": now, "session_id": session_id, "uid": uid},
            )
            db.commit()
            return {
                "focus_session_id": session_id,
                "minutes": 0,
                "is_test": True,
                "status": "completed",
                "already_completed": False,
            }

        # Only real elapsed whole minutes can be credited for normal focus.
        credited_minutes = min(session["planned_minutes"], int(elapsed_seconds // 60))
        db.execute(
            text("""
                UPDATE focus_sessions SET status = 'completed', ended_at = :ended_at
                WHERE id = :session_id AND student_id = :uid AND status = 'running'
            """),
            {"ended_at": now, "session_id": session_id, "uid": uid},
        )
        result = db.execute(
            text("""
                INSERT INTO study_records
                    (focus_session_id, student_id, subject_id,
                     started_at, ended_at, minutes, rating)
                VALUES
                    (:session_id, :uid, :subject_id,
                     :started_at, :ended_at, :minutes, :rating)
            """),
            {
                "session_id": session_id,
                "uid": uid,
                "subject_id": session["subject_id"],
                "started_at": session["started_at"],
                "ended_at": now,
                "minutes": credited_minutes,
                "rating": data.rating,
            },
        )
        record_id = result.lastrowid
        db.commit()  # Update and insert commit atomically.
        return {
            "id": record_id,
            "focus_session_id": session_id,
            "minutes": credited_minutes,
            "rating": data.rating,
            "started_at": session["started_at"],
            "ended_at": now,
            "is_test": False,
            "status": "completed",
            "already_completed": False,
        }
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Unable to complete session")


@router.post("/{session_id}/abandon")
def abandon_focus(
    session_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role("student")),
):
    uid = user["id"]
    try:
        session = _own_session(db, session_id, uid)
        if session["status"] == "completed":
            raise HTTPException(status_code=409, detail="Completed session cannot be abandoned")
        if session["status"] == "abandoned":
            db.rollback()
            return {"session_id": session_id, "status": "abandoned"}
        db.execute(
            text("""
                UPDATE focus_sessions
                SET status = 'abandoned', ended_at = UTC_TIMESTAMP(6)
                WHERE id = :session_id AND student_id = :uid
            """),
            {"session_id": session_id, "uid": uid},
        )
        db.commit()
        return {"session_id": session_id, "status": "abandoned"}
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Unable to abandon session")


@router.get("")
def my_sessions(
    db: Session = Depends(get_db),
    user=Depends(require_role("student")),
):
    rows = db.execute(
        text("""
            SELECT f.id, f.task_id, t.title AS task_title,
                   f.status, f.planned_minutes, f.rest_minutes,
                   f.is_test, f.started_at, f.ended_at
            FROM focus_sessions AS f
            JOIN tasks AS t ON t.id = f.task_id
            WHERE f.student_id = :uid
            ORDER BY f.id DESC LIMIT 30
        """),
        {"uid": user["id"]},
    ).mappings().all()
    return [dict(row) for row in rows]


@router.get("/records")
def my_study_records(
    db: Session = Depends(get_db),
    user=Depends(require_role("student")),
):
    rows = db.execute(
        text("""
            SELECT r.id, r.focus_session_id, r.subject_id,
                   s.subject_name, r.started_at, r.ended_at,
                   r.minutes, r.rating
            FROM study_records AS r
            JOIN subjects AS s ON s.id = r.subject_id
            WHERE r.student_id = :uid
            ORDER BY r.started_at DESC, r.id DESC
            LIMIT 100
        """),
        {"uid": user["id"]},
    ).mappings().all()
    return [dict(row) for row in rows]

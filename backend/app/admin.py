"""管理员端：科目维护与勋章规则维护（T3.4）。

边界
----
本模块**只**给管理员两类能力：科目字典（增改、启停）与勋章规则（增改、启停）。
系统里不存在"代学生补记时长"的接口：没有任何一个端点接受
`student_id + minutes`，管理员想写时长只能像学生一样调学生接口，而那是 403。

删除一律用 `enabled = FALSE` 而不是 DELETE：科目被任务与记录外键引用，
勋章规则被已颁发的勋章引用，物理删除会让历史数据失去解释。
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from .auth import require_role
from .database import get_db
from .scheduled import run_scan

router = APIRouter(prefix="/api/admin", tags=["管理端"])

logger = logging.getLogger("uvicorn.error")


class SubjectCreate(BaseModel):
    subject_name: str = Field(min_length=1, max_length=80)
    enabled: bool = True


class SubjectPatch(BaseModel):
    subject_name: str | None = Field(default=None, min_length=1, max_length=80)
    enabled: bool | None = None


class BadgeRuleCreate(BaseModel):
    badge_code: str = Field(min_length=1, max_length=50, pattern="^[a-z0-9_]+$")
    badge_name: str = Field(min_length=1, max_length=100)
    required_days: int = Field(default=7, ge=1, le=365)
    enabled: bool = True


class BadgeRulePatch(BaseModel):
    badge_name: str | None = Field(default=None, min_length=1, max_length=100)
    required_days: int | None = Field(default=None, ge=1, le=365)
    enabled: bool | None = None


def _subject_row(db: Session, subject_id: int) -> dict:
    row = db.execute(
        text("SELECT id, subject_name, enabled FROM subjects WHERE id = :sid"),
        {"sid": subject_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="科目不存在")
    return dict(row)


def _badge_rule_row(db: Session, rule_id: int) -> dict:
    row = db.execute(
        text("""
            SELECT id, badge_code, badge_name, required_days, enabled
            FROM badge_rules
            WHERE id = :rid
        """),
        {"rid": rule_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="勋章规则不存在")
    return dict(row)


@router.get("/subjects")
def list_subjects(
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    try:
        rows = db.execute(
            text("SELECT id, subject_name, enabled FROM subjects ORDER BY id")
        ).mappings().all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="科目维护暂不可用")
    return {
        "subjects": [
            {"subject_id": int(row["id"]), "subject_name": row["subject_name"],
             "enabled": bool(row["enabled"])}
            for row in rows
        ]
    }


@router.post("/subjects", status_code=201)
def create_subject(
    payload: SubjectCreate,
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    name = payload.subject_name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="科目名称不能为空")
    try:
        result = db.execute(
            text("INSERT INTO subjects (subject_name, enabled) VALUES (:name, :enabled)"),
            {"name": name, "enabled": payload.enabled},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="科目名称已存在")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="科目维护暂不可用")

    logger.info("管理员 %s 新增科目 %s", user["id"], name)
    return {"subject_id": int(result.lastrowid), "subject_name": name,
            "enabled": payload.enabled}


@router.patch("/subjects/{subject_id}")
def patch_subject(
    subject_id: int,
    payload: SubjectPatch,
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    row = _subject_row(db, subject_id)
    name = row["subject_name"] if payload.subject_name is None else payload.subject_name.strip()
    enabled = row["enabled"] if payload.enabled is None else payload.enabled
    if not name:
        raise HTTPException(status_code=422, detail="科目名称不能为空")

    try:
        db.execute(
            text("UPDATE subjects SET subject_name = :name, enabled = :enabled WHERE id = :sid"),
            {"name": name, "enabled": enabled, "sid": subject_id},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="科目名称已存在")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="科目维护暂不可用")

    logger.info("管理员 %s 修改科目 %s（enabled=%s）", user["id"], subject_id, enabled)
    return {"subject_id": subject_id, "subject_name": name, "enabled": bool(enabled)}


@router.get("/badge-rules")
def list_badge_rules(
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    try:
        rows = db.execute(
            text("""
                SELECT id, badge_code, badge_name, required_days, enabled
                FROM badge_rules
                ORDER BY id
            """)
        ).mappings().all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="勋章规则暂不可用")
    return {
        "rules": [
            {
                "rule_id": int(row["id"]),
                "badge_code": row["badge_code"],
                "badge_name": row["badge_name"],
                "required_days": int(row["required_days"]),
                "enabled": bool(row["enabled"]),
            }
            for row in rows
        ]
    }


@router.post("/badge-rules", status_code=201)
def create_badge_rule(
    payload: BadgeRuleCreate,
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    try:
        result = db.execute(
            text("""
                INSERT INTO badge_rules (badge_code, badge_name, required_days, enabled)
                VALUES (:code, :name, :days, :enabled)
            """),
            {
                "code": payload.badge_code,
                "name": payload.badge_name.strip(),
                "days": payload.required_days,
                "enabled": payload.enabled,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="勋章编码已存在")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="勋章规则暂不可用")

    return {
        "rule_id": int(result.lastrowid),
        "badge_code": payload.badge_code,
        "badge_name": payload.badge_name.strip(),
        "required_days": payload.required_days,
        "enabled": payload.enabled,
    }


@router.patch("/badge-rules/{rule_id}")
def patch_badge_rule(
    rule_id: int,
    payload: BadgeRulePatch,
    user=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    row = _badge_rule_row(db, rule_id)
    name = row["badge_name"] if payload.badge_name is None else payload.badge_name.strip()
    days = row["required_days"] if payload.required_days is None else payload.required_days
    enabled = row["enabled"] if payload.enabled is None else payload.enabled

    try:
        db.execute(
            text("""
                UPDATE badge_rules
                SET badge_name = :name, required_days = :days, enabled = :enabled
                WHERE id = :rid
            """),
            {"name": name, "days": days, "enabled": enabled, "rid": rule_id},
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="勋章规则暂不可用")

    logger.info("管理员 %s 修改勋章规则 %s（days=%s enabled=%s）",
                user["id"], rule_id, days, enabled)

    # 修改规则后立即按新条件补发一次：符合条件的学生不必等下一个定时扫描。
    # 扫描失败不影响规则修改本身（规则已提交），只在响应里报告补发状态。
    scan_result: dict = {"state": "skipped"}
    if enabled:
        try:
            scan_result = run_scan(db, trigger="manual")
        except HTTPException as exc:
            logger.warning("修改规则后补发扫描失败 rule=%s detail=%s", rule_id, exc.detail)
            scan_result = {"state": "unavailable", "detail": exc.detail}
        except Exception as exc:  # noqa: BLE001 - 补发失败不能影响规则修改
            logger.warning("修改规则后补发扫描异常 rule=%s err=%s", rule_id, exc)
            scan_result = {"state": "error", "detail": str(exc)}
    else:
        scan_result = {"state": "disabled"}

    scan_summary = scan_result.get("summary") or {}
    return {
        "rule_id": rule_id,
        "badge_code": row["badge_code"],
        "badge_name": name,
        "required_days": int(days),
        "enabled": bool(enabled),
        "badge_scan": {
            "state": scan_result.get("state"),
            "inserted": int(scan_summary.get("inserted", 0)),
            "eligible": int(scan_summary.get("eligible", 0)),
            "detail": scan_result.get("detail"),
        },
    }

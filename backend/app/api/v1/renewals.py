"""
Продление: у кого истекает (или истекло) удостоверение — по последнему
удостоверению каждого сотрудника по каждому виду обучения.

Вместо того чтобы компания рассылала списки по ПСП, методист видит, кого
пора обучать, и одной кнопкой создаёт из выбранных поток. Ответственный
ПСП (просмотр по организации) видит тот же список по своим сотрудникам.
"""
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select, func, and_

from app.api.deps import CurrentViewerAdmin, DB, org_scope_id
from app.models.assignment import UserCourseAssignment
from app.models.batch import TrainingBatch
from app.models.certificate import Certificate
from app.models.organization import Organization
from app.models.training_type import TrainingType
from app.models.user import User

router = APIRouter()

MAX_ROWS = 3000


@router.get("")
async def list_renewals(
    db: DB,
    admin: CurrentViewerAdmin,
    within_days: int = Query(60, ge=0, le=730),
    expired_days: int = Query(365, ge=0, le=3650),
    training_type_id: Optional[UUID] = None,
    organization_id: Optional[UUID] = None,
):
    today = date.today()
    horizon = today + timedelta(days=within_days)
    oldest = today - timedelta(days=expired_days)

    # Последнее удостоверение (по сроку) на пару «сотрудник + вид обучения».
    rn = func.row_number().over(
        # ГПМ — свой курс под ПромБез: продлевается отдельно от ПромБез.
        partition_by=(Certificate.user_id, Certificate.training_type_id,
                      func.coalesce(Certificate.course_variant, "")),
        order_by=(Certificate.valid_until.desc().nulls_last(), Certificate.issued_date.desc()),
    ).label("rn")
    latest = (
        select(Certificate.id, rn)
        .where(Certificate.user_id.is_not(None), Certificate.training_type_id.is_not(None))
        .subquery()
    )

    q = (
        select(Certificate, User, Organization.name, TrainingType)
        .join(latest, and_(latest.c.id == Certificate.id, latest.c.rn == 1))
        .join(User, User.id == Certificate.user_id)
        .outerjoin(Organization, Organization.id == User.organization_id)
        .join(TrainingType, TrainingType.id == Certificate.training_type_id)
        .where(
            User.is_active.is_(True),
            Certificate.valid_until.is_not(None),
            Certificate.valid_until <= horizon,
            Certificate.valid_until >= oldest,
        )
        .order_by(Certificate.valid_until, User.full_name)
        .limit(MAX_ROWS)
    )
    scope = org_scope_id(admin)
    if scope:
        q = q.where(User.organization_id == scope)
    elif organization_id:
        q = q.where(User.organization_id == organization_id)
    if training_type_id:
        q = q.where(Certificate.training_type_id == training_type_id)

    rows = (await db.execute(q)).all()

    # Уже направлен на продление: есть назначение в потоке ПОСЛЕ этого удостоверения.
    user_ids = list({u.id for _, u, _, _ in rows})
    enrolled: dict = {}
    if user_ids:
        res = await db.execute(
            select(UserCourseAssignment.user_id, UserCourseAssignment.assigned_at, TrainingBatch.number,
                   TrainingBatch.id)
            .join(TrainingBatch, TrainingBatch.id == UserCourseAssignment.batch_id)
            .where(UserCourseAssignment.user_id.in_(user_ids))
            .order_by(UserCourseAssignment.assigned_at.desc())
        )
        for uid, assigned_at, number, bid in res.all():
            enrolled.setdefault(uid, []).append((assigned_at.date() if assigned_at else None, number, bid))

    items = []
    for cert, user, org_name, tt in rows:
        batch = next(
            ((n, bid) for d, n, bid in enrolled.get(user.id, []) if d and d > cert.issued_date),
            None,
        )
        items.append({
            "certificate_id": str(cert.id),
            "certificate_number": cert.certificate_number,
            "valid_until": cert.valid_until,
            "days_left": (cert.valid_until - today).days,
            "training_type": {"id": str(tt.id), "name_short": cert.course_short or tt.name_short,
                              "name_ru": cert.course_name or tt.name_ru},
            "user": {
                "id": str(user.id),
                "full_name": user.full_name,
                "personnel_number": user.personnel_number or "",
                "position": user.position_raw or "",
                "organization_id": str(user.organization_id) if user.organization_id else None,
                "organization_name": org_name or "",
            },
            "enrolled_batch": {"id": str(batch[1]), "code": f"П-{batch[0]:04d}"} if batch else None,
        })

    by_org: dict[str, dict] = {}
    for it in items:
        key = it["user"]["organization_name"] or "—"
        s = by_org.setdefault(key, {"organization_name": key, "expired": 0, "soon": 0, "enrolled": 0})
        if it["enrolled_batch"]:
            s["enrolled"] += 1
        elif it["days_left"] < 0:
            s["expired"] += 1
        else:
            s["soon"] += 1

    return {
        "today": today,
        "items": items,
        "truncated": len(rows) >= MAX_ROWS,
        "by_organization": sorted(by_org.values(), key=lambda s: -(s["expired"] + s["soon"])),
    }

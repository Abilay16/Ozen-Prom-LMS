from uuid import UUID
from typing import Literal, Optional
from datetime import date, datetime, timezone

from pydantic import BaseModel, Field
from fastapi import APIRouter, Response, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload

from app.api.pagination import paged
from app.api.deps import CurrentAdmin, CurrentSuperAdmin, org_scope_id, DB
from app.models.user import User, AdminUser
from app.models.assignment import UserCourseAssignment, AssignmentStatus
from app.models.protocol import (
    Protocol, ProtocolCommissionMember, ProtocolParticipant,
    ProtocolStatus, CommissionRole, ParticipantResult, CheckType,
)
from app.models.certificate import Certificate
from app.models.training_type import TrainingType
from app.models.organization import Organization
from app.models.batch import TrainingBatch
from app.core.exceptions import NotFoundError, ConflictError
from app.utils.cms_parser import parse_cms, CMSParseError
from app.utils.eds_verify import verify_cms, EDSVerifyError
from app.utils.name_utils import names_match

router = APIRouter()


def _has_participant_from(org_id):
    """В протоколе есть участник из этой организации — сборные протоколы
    (люди из разных ПСП) видны просмотру каждой из них."""
    from sqlalchemy import exists
    return exists().where(
        ProtocolParticipant.protocol_id == Protocol.id,
        ProtocolParticipant.user_id == User.id,
        User.organization_id == org_id,
    )

# ── Pydantic schemas ─────────────────────────────────────────────────────────

class CommissionMemberIn(BaseModel):
    admin_user_id: Optional[UUID] = None   # if set, full_name is pulled from AdminUser
    full_name: Optional[str] = None         # required only when admin_user_id is absent
    position_title: Optional[str] = None
    role: CommissionRole  # "chair" | "member"
    sort_order: int = 0


class CommissionMemberOut(BaseModel):
    id: UUID
    admin_user_id: Optional[UUID]
    full_name: str
    position_title: Optional[str] = None
    role: CommissionRole
    sort_order: int
    signed_at: Optional[datetime] = None
    # ЭЦП fields
    signer_cert_serial: Optional[str] = None
    signer_cert_owner: Optional[str] = None
    signer_cert_valid_from: Optional[datetime] = None
    signer_cert_valid_to: Optional[datetime] = None
    signer_crypto_verified: Optional[bool] = None

    class Config:
        from_attributes = True


class ParticipantIn(BaseModel):
    full_name: str
    organization_name: Optional[str] = None
    position: Optional[str] = None
    education: Optional[str] = None
    result: Optional[ParticipantResult] = None
    user_id: Optional[UUID] = None
    sort_order: int = 0


class ParticipantUpdate(BaseModel):
    full_name: Optional[str] = None
    organization_name: Optional[str] = None
    position: Optional[str] = None
    education: Optional[str] = None
    result: Optional[ParticipantResult] = None


class ParticipantOut(BaseModel):
    id: UUID
    user_id: Optional[UUID]
    full_name: str
    organization_name: Optional[str] = None
    position: Optional[str]
    education: Optional[str]
    result: Optional[ParticipantResult]
    sort_order: int
    certificate_id: Optional[UUID] = None

    class Config:
        from_attributes = True

    @classmethod
    def from_orm_extended(cls, p: ProtocolParticipant):
        obj = cls.model_validate(p)
        if p.certificate:
            obj.certificate_id = p.certificate.id
        return obj


class BatchShort(BaseModel):
    id: UUID
    number: Optional[int] = None
    code: Optional[str] = None
    name: str
    organization_id: Optional[UUID] = None

    class Config:
        from_attributes = True


StaffCategory = Literal["itr", "workers"]


class ProtocolCreate(BaseModel):
    protocol_number: str
    batch_id: Optional[UUID] = None
    organization_id: Optional[UUID] = None
    training_type_id: UUID
    exam_date: date
    order_number: Optional[str] = None
    order_date: Optional[date] = None
    cert_signer_name: Optional[str] = None
    cert_signer_title: Optional[str] = None
    legal_basis: Optional[str] = None
    regulatory_docs: Optional[str] = None
    check_type: Optional[CheckType] = None
    validity_years_override: Optional[int] = None
    staff_category: Optional[StaffCategory] = None
    discipline_id: Optional[UUID] = None
    commission_members: list[CommissionMemberIn] = []
    participants: list[ParticipantIn] = []


class ProtocolUpdate(BaseModel):
    protocol_number: Optional[str] = None
    batch_id: Optional[UUID] = None
    organization_id: Optional[UUID] = None
    training_type_id: Optional[UUID] = None
    exam_date: Optional[date] = None
    order_number: Optional[str] = None
    order_date: Optional[date] = None
    cert_signer_name: Optional[str] = None
    cert_signer_title: Optional[str] = None
    legal_basis: Optional[str] = None
    regulatory_docs: Optional[str] = None
    check_type: Optional[CheckType] = None
    validity_years_override: Optional[int] = None
    staff_category: Optional[StaffCategory] = None
    discipline_id: Optional[UUID] = None
    status: Optional[ProtocolStatus] = None


class TrainingTypeShort(BaseModel):
    id: UUID
    code: str
    name_short: str
    validity_years: int

    class Config:
        from_attributes = True


class OrganizationShort(BaseModel):
    id: UUID
    name: str

    class Config:
        from_attributes = True


class ProtocolOut(BaseModel):
    id: UUID
    protocol_number: str
    batch_id: Optional[UUID]
    batch: Optional[BatchShort]
    organization_id: Optional[UUID]
    organization: Optional[OrganizationShort]
    training_type_id: Optional[UUID]
    training_type: Optional[TrainingTypeShort]
    exam_date: date
    order_number: Optional[str]
    order_date: Optional[date]
    cert_signer_name: Optional[str] = None
    cert_signer_title: Optional[str] = None
    legal_basis: Optional[str]
    regulatory_docs: Optional[str]
    check_type: Optional[CheckType] = None
    validity_years_override: Optional[int] = None
    staff_category: Optional[str] = None
    discipline_id: Optional[UUID] = None
    course_variant: Optional[str] = None
    status: ProtocolStatus
    created_at: datetime
    commission_members: list[CommissionMemberOut] = []
    participants: list[ParticipantOut] = []

    class Config:
        from_attributes = True


class ProtocolListItem(BaseModel):
    id: UUID
    protocol_number: str
    training_type: Optional[TrainingTypeShort]
    organization: Optional[OrganizationShort]
    exam_date: date
    status: ProtocolStatus
    participant_count: int = 0
    passed_count: int = 0

    class Config:
        from_attributes = True


# ── Helpers ──────────────────────────────────────────────────────────────────

def _load_options():
    return (
        # admin_user НЕ подгружаем: протокол отдаётся как ORM-объект, и
        # подгруженный AdminUser уходил в JSON вместе с password_hash.
        selectinload(Protocol.commission_members),
        selectinload(Protocol.participants).selectinload(ProtocolParticipant.certificate),
        selectinload(Protocol.training_type),
        selectinload(Protocol.organization),
        selectinload(Protocol.batch),
        selectinload(Protocol.discipline),
    )


async def _apply_discipline(db, protocol: Protocol) -> None:
    """Проверить дисциплину протокола и запомнить курс-вариант (ГПМ)."""
    from app.models.discipline import Discipline
    from app.services.course_variants import variant_for
    discipline = None
    if protocol.discipline_id:
        discipline = (await db.execute(
            select(Discipline).where(Discipline.id == protocol.discipline_id)
        )).scalar_one_or_none()
        if not discipline:
            raise HTTPException(status_code=422, detail="Дисциплина не найдена")
    tt = (await db.execute(
        select(TrainingType).where(TrainingType.id == protocol.training_type_id)
    )).scalar_one_or_none() if protocol.training_type_id else None
    protocol.course_variant = variant_for(discipline, tt.code if tt else None)


async def _get_protocol_or_404(protocol_id: UUID, db) -> Protocol:
    result = await db.execute(
        select(Protocol)
        .options(*_load_options())
        .where(Protocol.id == protocol_id)
    )
    protocol = result.scalar_one_or_none()
    if not protocol:
        raise NotFoundError("Протокол не найден")
    return protocol


async def _commission_from_previous(db, protocol: Protocol) -> list[CommissionMemberIn]:
    """Комиссия как в последнем протоколе того же вида (и той же категории).

    В учебном центре 18 человек могут входить в комиссию, а в протоколе их
    3–4, и состав у каждого вида свой. Раньше в новый протокол попадали все
    допущенные к комиссии — пришлось бы каждый раз удалять лишних.
    Выбывшие (отключённые или больше не в комиссии) не переносятся."""
    q = (
        select(Protocol)
        .options(selectinload(Protocol.commission_members).selectinload(ProtocolCommissionMember.admin_user))
        .where(Protocol.training_type_id == protocol.training_type_id, Protocol.id != protocol.id)
        .order_by(Protocol.exam_date.desc(), Protocol.created_at.desc())
        .limit(1)
    )
    if protocol.staff_category:
        q = q.where(Protocol.staff_category == protocol.staff_category)
    prev = (await db.execute(q)).scalar_one_or_none()
    if not prev:
        return []
    members = []
    for m in prev.commission_members:
        au = m.admin_user
        if m.admin_user_id and not (au and au.is_active and au.is_commission_eligible):
            continue
        members.append(CommissionMemberIn(
            admin_user_id=m.admin_user_id,
            full_name=None if m.admin_user_id else m.full_name,
            # У сотрудника берём текущую должность (могла смениться).
            position_title=None if m.admin_user_id else m.position_title,
            role=m.role,
            sort_order=len(members),
        ))
    if members and not any(m.role == CommissionRole.chair for m in members):
        members[0].role = CommissionRole.chair
    return members


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get("")
async def list_protocols(
    db: DB,
    admin: CurrentAdmin,
    training_type_id: Optional[UUID] = Query(None),
    organization_id: Optional[UUID] = Query(None),
    batch_id: Optional[UUID] = Query(None),
    status: Optional[ProtocolStatus] = Query(None),
    search: Optional[str] = Query(None),
    response: Response = None,
    skip: int = 0,
    limit: int = 50,
):
    q = (
        select(Protocol)
        .options(selectinload(Protocol.training_type), selectinload(Protocol.organization),
                 selectinload(Protocol.batch), selectinload(Protocol.discipline))
        .order_by(Protocol.exam_date.desc())
    )
    if training_type_id:
        q = q.where(Protocol.training_type_id == training_type_id)
    if organization_id:
        q = q.where(Protocol.organization_id == organization_id)
    if batch_id:
        q = q.where(Protocol.batch_id == batch_id)
    if status:
        q = q.where(Protocol.status == status)
    # An org viewer only sees protocols for their own organization — a
    # protocol's org can come from its own organization_id or, when that's
    # unset, from its batch's organization_id.
    org_id = org_scope_id(admin)
    if org_id:
        q = q.outerjoin(TrainingBatch, Protocol.batch_id == TrainingBatch.id).where(
            (Protocol.organization_id == org_id)
            | ((Protocol.organization_id.is_(None)) & (TrainingBatch.organization_id == org_id))
            | _has_participant_from(org_id)
        )
    if search and search.strip():
        # Поиск на сервере: раньше страница искала только среди 50 загруженных.
        term = f"%{search.strip()}%"
        org_ids = select(Organization.id).where(Organization.name.ilike(term))
        q = q.where(Protocol.protocol_number.ilike(term) | Protocol.organization_id.in_(org_ids))
    protocols = await paged(db, q, response, skip, limit)

    items = []
    for p in protocols:
        items.append({
            "id": p.id,
            "protocol_number": p.protocol_number,
            "training_type": p.training_type,
            "organization": p.organization,
            "batch": p.batch,
            "discipline": {"id": p.discipline.id, "name": p.discipline.name} if p.discipline else None,
            "course_variant": p.course_variant,
            "exam_date": p.exam_date,
            "status": p.status,
        })
    return items


@router.get("/commission-candidates")
async def list_commission_candidates(db: DB, admin: CurrentAdmin):
    """Return admin users eligible for commission membership."""
    result = await db.execute(
        select(AdminUser)
        .where(AdminUser.is_active == True, AdminUser.is_commission_eligible == True)  # noqa
        .order_by(AdminUser.full_name)
    )
    users = result.scalars().all()
    return [
        {"id": u.id, "full_name": u.full_name, "login": u.login,
         "position_title": u.position_title, "is_default_chair": u.is_default_chair}
        for u in users
    ]


async def _default_cert_signer(db, protocol: Protocol) -> tuple[str | None, str | None]:
    """Подписант из последнего протокола этого вида, иначе из настроек установки."""
    from app.core.config import settings
    row = (await db.execute(
        select(Protocol.cert_signer_name, Protocol.cert_signer_title)
        .where(Protocol.cert_signer_name.is_not(None), Protocol.training_type_id == protocol.training_type_id)
        .order_by(Protocol.created_at.desc()).limit(1)
    )).first()
    if row:
        return row[0], row[1]
    if settings.CERT_SIGNER_NAME:
        return settings.CERT_SIGNER_NAME, settings.CERT_SIGNER_TITLE or None
    return None, None


@router.get("/signer-suggestions")
async def signer_suggestions(db: DB, admin: CurrentAdmin):
    """Кто уже подписывал удостоверения — подсказки при выборе подписанта."""
    from app.core.config import settings
    rows = (await db.execute(
        select(Protocol.cert_signer_name, Protocol.cert_signer_title)
        .where(Protocol.cert_signer_name.is_not(None), Protocol.cert_signer_name != "")
        .group_by(Protocol.cert_signer_name, Protocol.cert_signer_title)
        .order_by(func.max(Protocol.created_at).desc())
        .limit(15)
    )).all()
    out = [{"name": n, "title": t} for n, t in rows]
    if settings.CERT_SIGNER_NAME and not any(o["name"] == settings.CERT_SIGNER_NAME for o in out):
        out.append({"name": settings.CERT_SIGNER_NAME, "title": settings.CERT_SIGNER_TITLE})
    return out


@router.get("/order-suggestions")
async def order_suggestions(db: DB, admin: CurrentAdmin, training_type_id: Optional[UUID] = None):
    """Приказы из прошлых протоколов — подсказки при вводе: приказ меняется,
    поэтому номер вводят вручную, но обычно повторяют один из прежних."""
    q = (
        select(Protocol.order_number, Protocol.order_date, func.max(Protocol.created_at).label("last"))
        .where(Protocol.order_number.is_not(None), Protocol.order_number != "")
        .group_by(Protocol.order_number, Protocol.order_date)
        .order_by(func.max(Protocol.created_at).desc())
        .limit(15)
    )
    if training_type_id:
        q = q.where(Protocol.training_type_id == training_type_id)
    return [{"order_number": n, "order_date": d} for n, d, _ in (await db.execute(q)).all()]


@router.post("", status_code=201)
async def create_protocol(data: ProtocolCreate, db: DB, admin: CurrentSuperAdmin):
    protocol = Protocol(
        protocol_number=data.protocol_number,
        batch_id=data.batch_id,
        organization_id=data.organization_id,
        training_type_id=data.training_type_id,
        exam_date=data.exam_date,
        order_number=data.order_number,
        order_date=data.order_date,
        cert_signer_name=(data.cert_signer_name or "").strip() or None,
        cert_signer_title=(data.cert_signer_title or "").strip() or None,
        legal_basis=data.legal_basis,
        regulatory_docs=data.regulatory_docs,
        check_type=data.check_type,
        validity_years_override=data.validity_years_override,
        staff_category=data.staff_category,
        discipline_id=data.discipline_id,
        created_by_id=admin.id,
    )
    await _apply_discipline(db, protocol)
    if not protocol.cert_signer_name:
        protocol.cert_signer_name, protocol.cert_signer_title = await _default_cert_signer(db, protocol)
    db.add(protocol)
    await db.flush()  # get protocol.id

    commission_members = data.commission_members
    if not commission_members:
        commission_members = await _commission_from_previous(db, protocol)
    if not commission_members:
        # No commission specified — default to the current pool of eligible
        # members (the one flagged is_default_chair becomes chair, or the
        # first eligible member if none is flagged). Still fully editable
        # afterwards on the protocol's draft page — add/remove works exactly
        # as if it had been picked by hand.
        elig_result = await db.execute(
            select(AdminUser)
            .where(AdminUser.is_active == True, AdminUser.is_commission_eligible == True)  # noqa
            .order_by(AdminUser.is_default_chair.desc(), AdminUser.full_name)
        )
        eligible = elig_result.scalars().all()
        commission_members = [
            CommissionMemberIn(
                admin_user_id=u.id,
                role=CommissionRole.chair if (u.is_default_chair or i == 0) else CommissionRole.member,
                sort_order=i,
            )
            for i, u in enumerate(eligible)
        ]

    for i, m in enumerate(commission_members):
        full_name = m.full_name
        position_title = m.position_title
        if m.admin_user_id:
            res = await db.execute(select(AdminUser).where(AdminUser.id == m.admin_user_id))
            au = res.scalar_one_or_none()
            if au:
                full_name = au.full_name
                if not position_title:
                    position_title = au.position_title
        db.add(ProtocolCommissionMember(
            protocol_id=protocol.id,
            admin_user_id=m.admin_user_id,
            full_name=full_name,
            position_title=position_title,
            role=m.role,
            sort_order=m.sort_order or i,
        ))

    for i, p in enumerate(data.participants):
        db.add(ProtocolParticipant(
            protocol_id=protocol.id,
            user_id=p.user_id,
            full_name=p.full_name,
            organization_name=p.organization_name,
            position=p.position,
            education=p.education,
            result=p.result,
            sort_order=p.sort_order or i,
        ))

    protocol_id_saved = protocol.id  # save before commit (expire_on_commit safety)
    await db.commit()
    return await _get_protocol_or_404(protocol_id_saved, db)


@router.get("/{protocol_id}")
async def get_protocol(protocol_id: UUID, db: DB, admin: CurrentAdmin):
    protocol = await _get_protocol_or_404(protocol_id, db)
    org_id = org_scope_id(admin)
    if org_id:
        effective_org = protocol.organization_id or (protocol.batch.organization_id if protocol.batch else None)
        if effective_org != org_id and not (await db.execute(
            select(Protocol.id).where(Protocol.id == protocol_id, _has_participant_from(org_id))
        )).first():
            raise NotFoundError("Протокол не найден")
    return protocol


@router.patch("/{protocol_id}")
async def update_protocol(protocol_id: UUID, data: ProtocolUpdate, db: DB, admin: CurrentSuperAdmin):
    protocol = await _get_protocol_or_404(protocol_id, db)
    updates = data.model_dump(exclude_unset=True)
    # Статус через PATCH меняется только «подписан → архив». На подпись —
    # через request-signatures, «подписан» — только подписью комиссии с ЭЦП.
    # Раньше здесь можно было выставить signed прямо из черновика.
    new_status = updates.get("status")
    if new_status is not None and new_status != protocol.status:
        if not (protocol.status == ProtocolStatus.signed and new_status == ProtocolStatus.archived):
            raise ConflictError("Статус протокола меняется только отправкой на подпись и подписью комиссии")
    if protocol.status == ProtocolStatus.archived:
        raise ConflictError("Нельзя редактировать архивный протокол")
    if protocol.status in (ProtocolStatus.signed, ProtocolStatus.awaiting_signatures):
        # Only allow archiving (status-only change) on locked protocols
        if set(updates.keys()) - {'status'}:
            raise ConflictError("Нельзя редактировать протокол на подписи или подписанный")
    for field, val in updates.items():
        setattr(protocol, field, val)
    if {"discipline_id", "training_type_id"} & set(updates):
        await _apply_discipline(db, protocol)
    await db.commit()
    return await _get_protocol_or_404(protocol_id, db)


@router.delete("/{protocol_id}", status_code=204)
async def delete_protocol(protocol_id: UUID, db: DB, admin: CurrentSuperAdmin):
    protocol = await _get_protocol_or_404(protocol_id, db)
    certs_q = await db.execute(
        select(Certificate).where(Certificate.protocol_id == protocol_id)
    )
    for cert in certs_q.scalars().all():
        await db.delete(cert)
    await db.delete(protocol)
    await db.commit()


# ── Commission members ────────────────────────────────────────────────────────

@router.post("/{protocol_id}/commission", status_code=201)
async def add_commission_member(
    protocol_id: UUID, data: CommissionMemberIn, db: DB, admin: CurrentSuperAdmin
):
    protocol = await _get_protocol_or_404(protocol_id, db)
    if protocol.status != ProtocolStatus.draft:
        raise ConflictError("Нельзя изменять комиссию после отправки на подпись")

    full_name = data.full_name
    if data.admin_user_id:
        res = await db.execute(select(AdminUser).where(AdminUser.id == data.admin_user_id))
        au = res.scalar_one_or_none()
        if not au:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Пользователь-администратор не найден")
        full_name = au.full_name
        if not data.position_title and au.position_title:
            position_title = au.position_title
        else:
            position_title = data.position_title
    else:
        position_title = data.position_title
    if not full_name:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Необходимо указать ФИО или выбрать пользователя")

    member = ProtocolCommissionMember(
        protocol_id=protocol_id,
        admin_user_id=data.admin_user_id,
        full_name=full_name,
        position_title=position_title,
        role=data.role,
        sort_order=data.sort_order,
    )
    db.add(member)
    await db.commit()
    return await _get_protocol_or_404(protocol_id, db)


@router.delete("/{protocol_id}/commission/{member_id}", status_code=204)
async def remove_commission_member(
    protocol_id: UUID, member_id: UUID, db: DB, admin: CurrentSuperAdmin
):
    result = await db.execute(
        select(ProtocolCommissionMember).where(
            ProtocolCommissionMember.id == member_id,
            ProtocolCommissionMember.protocol_id == protocol_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise NotFoundError("Член комиссии не найден")
    proto_status = await db.execute(select(Protocol.status).where(Protocol.id == protocol_id))
    if proto_status.scalar_one_or_none() != ProtocolStatus.draft:
        raise ConflictError("Нельзя изменять комиссию после отправки на подпись")
    await db.delete(member)
    await db.commit()


# ── Request signatures / Sign ─────────────────────────────────────────────────

@router.post("/{protocol_id}/request-signatures")
async def request_signatures(protocol_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """Move protocol from draft → awaiting_signatures."""
    protocol = await _get_protocol_or_404(protocol_id, db)
    if protocol.status != ProtocolStatus.draft:
        raise ConflictError("Только черновик можно отправить на подпись")
    if not protocol.commission_members:
        raise HTTPException(status_code=400, detail="Добавьте состав комиссии перед отправкой на подпись")
    if not protocol.participants:
        raise HTTPException(status_code=400, detail="В протоколе нет участников")
    no_result = [p.full_name for p in protocol.participants if p.result is None]
    if no_result:
        # Без результата человек не получит удостоверение, а после подписи
        # протокол уже не поправить.
        raise HTTPException(
            status_code=400,
            detail="Укажите результат (сдал / не сдал): " + ", ".join(no_result[:5]) + (" и др." if len(no_result) > 5 else ""),
        )
    protocol.status = ProtocolStatus.awaiting_signatures
    await db.commit()
    return await _get_protocol_or_404(protocol_id, db)


class SignRequest(BaseModel):
    # Base64 CMS from NCALayer — required, signing without EDS is not allowed.
    # min_length=1 matters: an empty string is still a valid `str` to Pydantic,
    # and `if body.cms:` further down treats "" as falsy and silently skips
    # every ЭЦП check — this closes that bypass at the schema level.
    cms: str = Field(min_length=1)


def _build_signature_payload(protocol: Protocol) -> str:
    """Canonical string the signer passes to NCALayer. Deterministic: same
    inputs always produce the same output. Shared by signature-payload (what
    we ask NCALayer to sign) and sign (what we re-derive to verify against),
    so the two can never silently drift apart."""
    participant_part = "|".join(
        f"{p.full_name}:{p.result.value if p.result else 'none'}"
        for p in sorted(protocol.participants, key=lambda p: str(p.id))
    )
    return (
        f"PROTOCOL:{protocol.protocol_number}"
        f":{protocol.exam_date.isoformat()}"
        f":{str(protocol.id)}"
        f":{participant_part}"
    )


@router.get("/{protocol_id}/signature-payload")
async def get_signature_payload(protocol_id: UUID, db: DB, admin: CurrentAdmin):
    protocol = await _get_protocol_or_404(protocol_id, db)
    return {"payload": _build_signature_payload(protocol)}


@router.post("/{protocol_id}/sign")
async def sign_protocol(protocol_id: UUID, db: DB, admin: CurrentAdmin,
                        body: SignRequest):
    """
    Current admin signs their commission slot.
    - Members (role=member) can sign at any time while awaiting_signatures.
    - Chair can sign ONLY after all members have signed → triggers status = signed.
    """
    # Блокируем строку протокола до конца транзакции: двойной клик «Подписать»
    # шёл двумя параллельными запросами, оба видели слот неподписанным и оба
    # выдавали удостоверения (второй падал 500 на уникальности номера).
    await db.execute(select(Protocol.id).where(Protocol.id == protocol_id).with_for_update())
    protocol = await _get_protocol_or_404(protocol_id, db)
    if protocol.status != ProtocolStatus.awaiting_signatures:
        raise ConflictError("Протокол не находится на стадии подписания")

    # Find current admin's slot in commission
    my_slot = next(
        (m for m in protocol.commission_members if m.admin_user_id == admin.id),
        None
    )
    if not my_slot:
        raise HTTPException(status_code=403, detail="Вы не являетесь членом данной комиссии")
    if my_slot.signed_at:
        raise HTTPException(status_code=409, detail="Вы уже подписали этот протокол")

    if my_slot.role == CommissionRole.chair:
        # Chair must sign last — check all members already signed
        unsigned_members = [
            m for m in protocol.commission_members
            if m.role == CommissionRole.member and not m.signed_at
        ]
        if unsigned_members:
            names = ", ".join(m.full_name for m in unsigned_members)
            raise HTTPException(
                status_code=400,
                detail=f"Ещё не подписали: {names}"
            )

    my_slot.signed_at = datetime.now(timezone.utc)

    # Parse CMS and store certificate info (always required)
    if body.cms:
        try:
            cert_info = parse_cms(body.cms)
        except CMSParseError as e:
            raise HTTPException(status_code=422, detail=f"Неверная ЭЦП подпись: {e}")

        # Verify the certificate belongs to the signing admin
        if not names_match(cert_info.owner, admin.full_name):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"ЭЦП не соответствует вашей учётной записи. "
                    f"В сертификате: '{cert_info.owner}', "
                    f"в системе: '{admin.full_name}'. "
                    f"Используйте ЭЦП, оформленную на ваше имя."
                ),
            )

        # Verify certificate is not expired
        now = datetime.now(timezone.utc)
        if cert_info.valid_to < now:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Сертификат ЭЦП просрочен. "
                    f"Срок действия истёк: {cert_info.valid_to.strftime('%d.%m.%Y')}."
                ),
            )

        # Real cryptographic verification: signature bytes + chain to the
        # actual НУЦ РК root CA (RSA certs — GOST certs can't be math-
        # verified here, see eds_verify.py docstring for why; those only
        # get the structural chain check above plus name/expiry).
        try:
            payload_bytes = _build_signature_payload(protocol).encode("utf-8")
            verify_result = verify_cms(body.cms, payload_bytes)
        except EDSVerifyError as e:
            raise HTTPException(status_code=422, detail=f"Не удалось проверить ЭЦП: {e}")

        if verify_result.algorithm == "RSA" and not (verify_result.signature_valid and verify_result.chain_valid):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Криптографическая проверка ЭЦП не пройдена: "
                    + "; ".join(verify_result.warnings or ["неизвестная ошибка проверки"])
                ),
            )

        my_slot.signature_cms = body.cms
        my_slot.signer_cert_serial = cert_info.serial
        my_slot.signer_cert_owner = cert_info.owner
        my_slot.signer_cert_valid_from = cert_info.valid_from
        my_slot.signer_cert_valid_to = cert_info.valid_to
        my_slot.signer_crypto_verified = verify_result.crypto_verified and verify_result.signature_valid and verify_result.chain_valid

    # Finalize: chair signed, OR everyone signed (commission has no chair)
    has_chair = any(m.role == CommissionRole.chair for m in protocol.commission_members)
    all_signed = all(m.signed_at for m in protocol.commission_members)
    if (my_slot.role == CommissionRole.chair) or (not has_chair and all_signed):
        protocol.status = ProtocolStatus.signed
        await _do_issue_certificates(protocol, db)

    await db.commit()
    protocol = await _get_protocol_or_404(protocol_id, db)
    return ProtocolOut.model_validate(protocol)


# ── Participants ──────────────────────────────────────────────────────────────

@router.post("/{protocol_id}/participants", status_code=201)
async def add_participant(
    protocol_id: UUID, data: ParticipantIn, db: DB, admin: CurrentSuperAdmin
):
    protocol = await _get_protocol_or_404(protocol_id, db)
    if protocol.status in (ProtocolStatus.signed, ProtocolStatus.awaiting_signatures):
        raise ConflictError("Протокол нельзя изменять после отправки на подпись")
    count = len(protocol.participants)
    participant = ProtocolParticipant(
        protocol_id=protocol_id,
        user_id=data.user_id,
        full_name=data.full_name,
        organization_name=data.organization_name,
        position=data.position,
        education=data.education,
        result=data.result,
        sort_order=data.sort_order or count,
    )
    db.add(participant)
    await db.commit()
    return await _get_protocol_or_404(protocol_id, db)


@router.patch("/{protocol_id}/participants/{participant_id}")
async def update_participant(
    protocol_id: UUID, participant_id: UUID, data: ParticipantUpdate,
    db: DB, admin: CurrentSuperAdmin
):
    result = await db.execute(
        select(ProtocolParticipant).where(
            ProtocolParticipant.id == participant_id,
            ProtocolParticipant.protocol_id == protocol_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError("Участник не найден")
    protocol_check = await _get_protocol_or_404(protocol_id, db)
    if protocol_check.status in (ProtocolStatus.signed, ProtocolStatus.awaiting_signatures):
        raise ConflictError("Протокол нельзя изменять после отправки на подпись")
    for field, val in data.model_dump(exclude_unset=True).items():
        setattr(p, field, val)
    await db.commit()
    return await _get_protocol_or_404(protocol_id, db)


@router.delete("/{protocol_id}/participants/{participant_id}", status_code=204)
async def remove_participant(
    protocol_id: UUID, participant_id: UUID, db: DB, admin: CurrentSuperAdmin
):
    result = await db.execute(
        select(ProtocolParticipant).where(
            ProtocolParticipant.id == participant_id,
            ProtocolParticipant.protocol_id == protocol_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError("Участник не найден")
    protocol_check = await _get_protocol_or_404(protocol_id, db)
    if protocol_check.status in (ProtocolStatus.signed, ProtocolStatus.awaiting_signatures):
        raise ConflictError("Протокол нельзя изменять после отправки на подпись")
    await db.delete(p)
    await db.commit()


# ── Import participants from batch ────────────────────────────────────────────

async def _discipline_filter(protocol: Protocol, db) -> list:
    """Протокол по одной дисциплине — только сдавшие её.

    Если дисциплина не выбрана, а в потоке их несколько, берём ту, что
    соответствует виду обучения протокола (код дисциплины = код вида):
    иначе в протокол БиОТ попадали сдавшие ГО или ПТМ, но не сдавшие БиОТ."""
    if protocol.discipline_id:
        return [UserCourseAssignment.discipline_id == protocol.discipline_id]
    if not (protocol.batch_id and protocol.training_type_id):
        return []
    from app.models.discipline import Discipline
    batch = await db.get(TrainingBatch, protocol.batch_id)
    tt = await db.get(TrainingType, protocol.training_type_id)
    ids = [UUID(str(i)) for i in (batch.discipline_ids or [])] if batch else []
    if not (ids and tt and tt.code):
        return []
    matched = (await db.execute(
        select(Discipline.id).where(Discipline.id.in_(ids), func.lower(Discipline.code) == tt.code.lower())
    )).scalars().all()
    return [UserCourseAssignment.discipline_id.in_(matched)] if matched else []


@router.post("/{protocol_id}/import-participants")
async def import_participants_from_batch(protocol_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """
    Импортировать участников из потока (batch), привязанного к протоколу.
    Пропускает пользователей, которые уже есть в протоколе.
    """
    protocol = await _get_protocol_or_404(protocol_id, db)

    if not protocol.batch_id:
        raise HTTPException(status_code=400, detail="Протокол не привязан к потоку")

    if protocol.status == ProtocolStatus.signed:
        raise HTTPException(status_code=409, detail="Протокол уже подписан")

    if protocol.status == ProtocolStatus.awaiting_signatures:
        raise HTTPException(status_code=409, detail="Протокол на подписи, изменение участников недоступно")

    discipline_filter = await _discipline_filter(protocol, db)

    # Distinct users assigned to this batch WHO HAVE PASSED.
    # We only import passed participants — users with other statuses are silently skipped.
    # This avoids blocking the import when some batch members haven't started yet.
    result = await db.execute(
        select(User)
        .join(UserCourseAssignment, UserCourseAssignment.user_id == User.id)
        .where(
            UserCourseAssignment.batch_id == protocol.batch_id,
            UserCourseAssignment.status == AssignmentStatus.passed,
            *discipline_filter,
        )
        .distinct()
        .options(selectinload(User.position), selectinload(User.organization))
    )
    batch_users = result.scalars().all()

    # Users already in the protocol
    existing_user_ids = {p.user_id for p in protocol.participants if p.user_id}

    # Не тянуть тех, чья ЭТА сдача уже оформлена другим протоколом того же
    # вида (потоки бывают переиспользованы, и повторный импорт подтянул бы
    # уже проэкзаменованных). Раньше исключались все, кто когда-либо сдавал
    # этот вид, — и при продлении через год работник не попадал в новый
    # протокол и не получал новое удостоверение. Теперь «уже оформлен» —
    # только если тот экзамен не раньше, чем человек сдал тест в этом потоке.
    already_passed_ids = set()
    if protocol.training_type_id:
        from sqlalchemy import func as _f
        done_rows = await db.execute(
            select(UserCourseAssignment.user_id, _f.max(UserCourseAssignment.completed_at))
            .where(
                UserCourseAssignment.batch_id == protocol.batch_id,
                UserCourseAssignment.status == AssignmentStatus.passed,
                *discipline_filter,
            )
            .group_by(UserCourseAssignment.user_id)
        )
        passed_on = {uid: (ts.date() if ts else None) for uid, ts in done_rows.all()}
        passed_q = await db.execute(
            select(ProtocolParticipant.user_id, Protocol.exam_date)
            .join(Protocol, Protocol.id == ProtocolParticipant.protocol_id)
            .where(
                Protocol.training_type_id == protocol.training_type_id,
                # ПромБез и ГПМ — один вид обучения, но разные документы:
                # протокол по ПромБез не значит, что ГПМ уже оформлен.
                Protocol.discipline_id.is_not_distinct_from(protocol.discipline_id),
                Protocol.id != protocol_id,
                ProtocolParticipant.result == ParticipantResult.passed,
                ProtocolParticipant.user_id.in_(list(passed_on)),
            )
        )
        for uid, exam_date in passed_q.all():
            done = passed_on.get(uid)
            # Дата сдачи неизвестна (старые данные) — по-старому считаем оформленным.
            if done is None or (exam_date and exam_date >= done):
                already_passed_ids.add(uid)

    # Resolve organization name from protocol → batch → org
    org_name = None
    org_id = protocol.organization_id
    if not org_id and protocol.batch_id:
        batch_res = await db.execute(select(TrainingBatch).where(TrainingBatch.id == protocol.batch_id))
        batch = batch_res.scalar_one_or_none()
        if batch:
            org_id = batch.organization_id
    if org_id:
        org_res = await db.execute(select(Organization).where(Organization.id == org_id))
        org = org_res.scalar_one_or_none()
        org_name = org.name if org else None

    added = []
    skipped_already_certified = 0
    for i, user in enumerate(batch_users):
        if user.id in existing_user_ids:
            continue
        if user.id in already_passed_ids:
            skipped_already_certified += 1
            continue
        position_str = user.position_raw or (user.position.name if user.position else None)
        # Fall back to the worker's own organization when the protocol/batch
        # itself has none set — otherwise "Место работы" ends up blank on
        # their certificate even though it's filled in on their user profile.
        participant_org_name = org_name or (user.organization.name if user.organization else None)
        db.add(ProtocolParticipant(
            protocol_id=protocol_id,
            user_id=user.id,
            full_name=user.full_name,
            organization_name=participant_org_name,
            position=position_str,
            education=user.education,
            sort_order=len(protocol.participants) + i,
            # Импортируются только сдавшие тест — результат известен сразу,
            # комиссия может поменять его до отправки на подпись.
            result=ParticipantResult.passed,
        ))
        added.append(user.full_name)

    await db.commit()
    protocol = await _get_protocol_or_404(protocol_id, db)
    return {
        "added": len(added),
        "names": added,
        "skipped_already_certified": skipped_already_certified,
        "protocol": ProtocolOut.model_validate(protocol),
    }


async def _do_issue_certificates(protocol: Protocol, db) -> tuple[list[str], list[str]]:
    """
    Issue certificates for all participants whose result=passed and who have no cert yet.
    Returns (issued_names, skipped_participant_ids).
    Does NOT commit — caller is responsible.
    """
    # Load training type for validity period
    tt_result = await db.execute(
        select(TrainingType).where(TrainingType.id == protocol.training_type_id)
    )
    training_type = tt_result.scalar_one_or_none()
    validity_years = protocol.validity_years_override or (training_type.validity_years if training_type else 1)
    # validity_years == 0 у вида обучения — удостоверение бессрочное.

    # Load organization name (from protocol or batch)
    org_name = None
    org_id = protocol.organization_id
    if not org_id and protocol.batch_id:
        batch_result = await db.execute(
            select(TrainingBatch).where(TrainingBatch.id == protocol.batch_id)
        )
        batch = batch_result.scalar_one_or_none()
        if batch:
            org_id = batch.organization_id
    if org_id:
        org_result = await db.execute(
            select(Organization).where(Organization.id == org_id)
        )
        org = org_result.scalar_one_or_none()
        org_name = org.name if org else None

    issued: list[str] = []
    skipped: list[str] = []

    from app.services.course_variants import course_short
    short = course_short(protocol.course_variant) or (training_type.name_short if training_type else None)
    code = short.upper().replace(" ", "") if short else "CERT"
    date_str = protocol.exam_date.strftime("%Y%m%d")
    prefix = f"{code}-{date_str}-"
    # Два протокола одного типа с одной датой экзамена, подписанные
    # одновременно, иначе посчитали бы одинаковый max и выдали те же номера.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:p))"), {"p": prefix})
    # The old scheme picked 4 random digits (str(uuid4().int)[:4]), which
    # only has ~10,000 distinct values per training type per day — with the
    # certificate_number column UNIQUE, a collision aborted the whole insert
    # batch and turned certificate issuance into a 500. Replaced that with a
    # running sequence per (training type, date) — but basing it on
    # COUNT(*) of remaining rows turned out to have its own collision: if
    # any certificate with that prefix is ever deleted (participant removed,
    # or — as happened in production — a protocol deleted and recreated
    # after fixing a participant's position), the count drops below the
    # highest number actually issued so far, and the next batch's numbers
    # walk straight back into a still-existing higher one from an earlier,
    # unrelated protocol with the same training type + exam date. Use the
    # highest existing numeric suffix instead of a row count, so deleted
    # certificates leave gaps rather than reusable numbers.
    existing_numbers = (await db.execute(
        select(Certificate.certificate_number).where(Certificate.certificate_number.like(f"{prefix}%"))
    )).scalars().all()
    max_seq = 0
    for num in existing_numbers:
        suffix = num[len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    next_seq = max_seq + 1

    for participant in protocol.participants:
        if participant.result != ParticipantResult.passed:
            continue
        if participant.certificate:
            skipped.append(str(participant.id))
            continue

        cert_number = f"{prefix}{next_seq:04d}"
        next_seq += 1

        issued_date = protocol.exam_date
        if not validity_years:
            valid_until = None  # срок 0 — бессрочно (ГО: обучаются один раз)
        else:
            try:
                valid_until = issued_date.replace(year=issued_date.year + validity_years)
            except ValueError:
                valid_until = issued_date.replace(year=issued_date.year + validity_years, day=28)

        cert = Certificate(
            certificate_number=cert_number,
            user_id=participant.user_id,
            protocol_id=protocol.id,
            participant_id=participant.id,
            training_type_id=protocol.training_type_id,
            full_name=participant.full_name,
            organization_name=participant.organization_name or org_name,
            position=participant.position,
            issued_date=issued_date,
            valid_until=valid_until,
            course_variant=protocol.course_variant,
        )
        db.add(cert)
        issued.append(participant.full_name)

    return issued, skipped


# ── Issue certificates ────────────────────────────────────────────────────────

@router.post("/{protocol_id}/issue-certificates")
async def issue_certificates(protocol_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """
    Выдать удостоверения всем участникам со статусом 'passed', у которых ещё нет удостоверения.
    Только для подписанных протоколов.
    """
    protocol = await _get_protocol_or_404(protocol_id, db)
    if protocol.status != ProtocolStatus.signed:
        raise HTTPException(status_code=400, detail="Удостоверения можно выдавать только по подписанному протоколу")

    issued, skipped = await _do_issue_certificates(protocol, db)
    await db.commit()
    return {"issued": issued, "skipped_already_issued": skipped}

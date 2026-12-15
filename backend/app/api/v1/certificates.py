import uuid
from uuid import UUID
from typing import Optional
from datetime import date, datetime

from pydantic import BaseModel
from fastapi import APIRouter, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.pagination import paged
from app.api.deps import CurrentAdmin, CurrentSuperAdmin, CurrentLearner, org_scope_id, DB
from app.models.certificate import Certificate
from app.models.user import User
from app.models.protocol import Protocol, ProtocolParticipant
from app.models.user_document import UserDocument
from app.core.exceptions import NotFoundError

router = APIRouter()          # mounted at /admin/certificates
learner_router = APIRouter()  # mounted at /learner/certificates
public_router = APIRouter()   # mounted at / (no prefix)


# ── Schemas ───────────────────────────────────────────────────────────────────

class TrainingTypeShort(BaseModel):
    id: UUID
    code: str
    name_short: str
    validity_years: int

    class Config:
        from_attributes = True


class CertificateOut(BaseModel):
    id: UUID
    certificate_number: str
    user_id: Optional[UUID]
    protocol_id: Optional[UUID]
    full_name: str
    organization_name: Optional[str]
    position: Optional[str]
    training_type: Optional[TrainingTypeShort]
    issued_date: date
    valid_until: Optional[date]
    is_renewal: bool
    course_variant: Optional[str] = None
    course_name: Optional[str] = None
    course_short: Optional[str] = None
    pdf_path: Optional[str]
    photo_url: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class CertificateCreate(BaseModel):
    certificate_number: str
    user_id: Optional[UUID] = None
    protocol_id: Optional[UUID] = None
    participant_id: Optional[UUID] = None
    training_type_id: Optional[UUID] = None
    full_name: str
    organization_name: Optional[str] = None
    position: Optional[str] = None
    issued_date: date
    valid_until: Optional[date] = None
    is_renewal: bool = False


class CertificateUpdate(BaseModel):
    certificate_number: Optional[str] = None
    full_name: Optional[str] = None
    organization_name: Optional[str] = None
    position: Optional[str] = None
    issued_date: Optional[date] = None
    valid_until: Optional[date] = None


# ── Admin routes ──────────────────────────────────────────────────────────────

@router.get("")
async def list_certificates(
    db: DB,
    admin: CurrentAdmin,
    user_id: Optional[UUID] = Query(None),
    training_type_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None),
    response: Response = None,
    skip: int = 0,
    limit: int = 50,
):
    q = (
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .order_by(Certificate.issued_date.desc())
    )
    if user_id:
        q = q.where(Certificate.user_id == user_id)
    if training_type_id:
        q = q.where(Certificate.training_type_id == training_type_id)
    if search:
        term = f"%{search.strip()}%"
        q = q.where(Certificate.full_name.ilike(term) | Certificate.certificate_number.ilike(term))
    # Certificates have no organization FK of their own — scope an org
    # viewer via the issuing user's current organization.
    org_id = org_scope_id(admin)
    if org_id:
        q = q.join(User, Certificate.user_id == User.id).where(User.organization_id == org_id)
    return await paged(db, q, response, skip, limit)


@router.post("", status_code=201, response_model=CertificateOut)
async def create_certificate(data: CertificateCreate, db: DB, admin: CurrentSuperAdmin):
    from app.core.exceptions import ConflictError
    existing = await db.execute(
        select(Certificate).where(Certificate.certificate_number == data.certificate_number)
    )
    if existing.scalar_one_or_none():
        raise ConflictError("Удостоверение с таким номером уже существует")
    cert = Certificate(**data.model_dump())
    db.add(cert)
    await db.commit()
    await db.refresh(cert)
    return cert


async def _resolve_photo_url(db, user_id: Optional[UUID]) -> Optional[str]:
    if not user_id:
        return None
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    return f"/api/v1/users/{user_id}/photo" if user and user.photo_path else None


@router.get("/{cert_id}", response_model=CertificateOut)
async def get_certificate(cert_id: UUID, db: DB, admin: CurrentAdmin):
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.id == cert_id)
    )
    cert = result.scalar_one_or_none()
    if not cert:
        raise NotFoundError("Удостоверение не найдено")
    org_id = org_scope_id(admin)
    if org_id:
        owner = (await db.execute(select(User).where(User.id == cert.user_id))).scalar_one_or_none()
        if not owner or owner.organization_id != org_id:
            raise NotFoundError("Удостоверение не найдено")
    out = CertificateOut.model_validate(cert)
    out.photo_url = await _resolve_photo_url(db, cert.user_id)
    return out


@router.patch("/{cert_id}", response_model=CertificateOut)
async def update_certificate(cert_id: UUID, data: CertificateUpdate, db: DB, admin: CurrentSuperAdmin):
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.id == cert_id)
    )
    cert = result.scalar_one_or_none()
    if not cert:
        raise NotFoundError("Удостоверение не найдено")
    for field, val in data.model_dump(exclude_none=True).items():
        setattr(cert, field, val)
    await db.commit()
    await db.refresh(cert)
    return cert


@router.delete("/{cert_id}", status_code=204)
async def delete_certificate(cert_id: UUID, db: DB, admin: CurrentSuperAdmin):
    result = await db.execute(select(Certificate).where(Certificate.id == cert_id))
    cert = result.scalar_one_or_none()
    if not cert:
        raise NotFoundError("Удостоверение не найдено")
    await db.delete(cert)
    await db.commit()


# ── Learner route ─────────────────────────────────────────────────────────────

@learner_router.get("")
async def my_certificates(db: DB, learner: CurrentLearner):
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.user_id == learner.id)
        .order_by(Certificate.issued_date.desc())
    )
    return result.scalars().all()


@learner_router.get("/{cert_id}", response_model=CertificateOut)
async def my_certificate_detail(cert_id: UUID, db: DB, learner: CurrentLearner):
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.id == cert_id, Certificate.user_id == learner.id)
    )
    cert = result.scalar_one_or_none()
    if not cert:
        raise NotFoundError("Удостоверение не найдено")
    out = CertificateOut.model_validate(cert)
    out.photo_url = await _resolve_photo_url(db, cert.user_id)
    return out


# ── Public verification ───────────────────────────────────────────────────────

def _cert_status(valid_until: date | None) -> str:
    if not valid_until:
        return "active"
    today = date.today()
    delta = (valid_until - today).days
    if delta < 0:
        return "expired"
    if delta < 30:
        return "expiring_soon"
    return "active"


@public_router.get("/verify/worker/{token}")
async def verify_worker(token: uuid.UUID, db: DB):
    """Public worker card — all certificates for one worker by verify_token."""
    result = await db.execute(
        select(User)
        .options(selectinload(User.organization))
        .where(User.verify_token == token, User.is_active == True)  # noqa: E712
    )
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("Карточка работника не найдена")

    certs_q = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.user_id == user.id)
        .order_by(Certificate.issued_date.desc())
    )
    certs = certs_q.scalars().all()

    docs_q = await db.execute(
        select(UserDocument)
        .where(UserDocument.user_id == user.id)
        .order_by(UserDocument.uploaded_at.desc())
    )
    docs = docs_q.scalars().all()

    return {
        "full_name": user.full_name,
        "organization_name": user.organization.name if user.organization else None,
        "position": user.position_raw,
        "photo_url": f"/api/v1/users/{user.id}/photo" if user.photo_path else None,
        "certificates": [
            {
                "id": c.id,
                "certificate_number": c.certificate_number,
                "training_type_name": c.course_short or (c.training_type.name_short if c.training_type else None),
                "course_variant": c.course_variant,
                "training_type_code": c.training_type.code if c.training_type else None,
                "issued_date": c.issued_date,
                "valid_until": c.valid_until,
                "status": _cert_status(c.valid_until),
            }
            for c in certs
        ],
        # Scans/other documents the worker uploaded themselves (e.g. an
        # электробезопасность certificate issued outside this system) —
        # shown on the same public card so an inspector scanning the QR
        # sees everything in one place, not just system-issued certificates.
        "documents": [
            {
                "id": d.id,
                "title": d.title,
                "original_filename": d.original_filename,
                "mime_type": d.mime_type,
                "uploaded_at": d.uploaded_at,
            }
            for d in docs
        ],
    }


@public_router.get("/verify/documents/{doc_id}/download")
async def download_worker_document(doc_id: uuid.UUID, db: DB):
    """Public download for a worker-uploaded document shown on the worker
    card — same no-login-required model as certificate verification itself;
    the id is an unguessable UUID, not an index."""
    import os
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    result = await db.execute(select(UserDocument).where(UserDocument.id == doc_id))
    doc = result.scalar_one_or_none()
    if not doc:
        raise NotFoundError("Документ не найден")
    if not os.path.exists(doc.file_path):
        raise HTTPException(404, "Файл не найден на сервере")

    return FileResponse(
        doc.file_path,
        media_type=doc.mime_type or "application/octet-stream",
        filename=doc.original_filename,
    )


@public_router.get("/verify/{cert_id}")
async def verify_certificate(cert_id: UUID, db: DB):
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.training_type))
        .where(Certificate.id == cert_id)
    )
    cert = result.scalar_one_or_none()
    if not cert:
        raise NotFoundError("Удостоверение не найдено или недействительно")

    # Load protocol + commission signatures
    protocol_number = None
    signers = []
    proto = None
    if cert.protocol_id:
        proto_q = await db.execute(
            select(Protocol)
            .options(selectinload(Protocol.commission_members))
            .where(Protocol.id == cert.protocol_id)
        )
        proto = proto_q.scalar_one_or_none()
        if proto:
            protocol_number = proto.protocol_number
            signers = [
                {
                    "full_name": m.full_name,
                    "role": m.role.value,
                    "cert_owner": m.signer_cert_owner,
                    "signed_at": m.signed_at.isoformat() if m.signed_at else None,
                }
                for m in proto.commission_members
                if m.signed_at
            ]

    status = _cert_status(cert.valid_until)

    # Load photo_path to know if a photo exists
    photo_url = None
    if cert.user_id:
        user_q = await db.execute(select(User).where(User.id == cert.user_id))
        cert_user = user_q.scalar_one_or_none()
        if cert_user and cert_user.photo_path:
            photo_url = f"/api/v1/users/{cert.user_id}/photo"

    protocol_out = None
    if proto:
        protocol_out = {
            "protocol_number": proto.protocol_number,
            "exam_date": proto.exam_date,
            "check_type": proto.check_type.value if proto.check_type else None,
            "cert_signer_name": proto.cert_signer_name,
            "cert_signer_title": proto.cert_signer_title,
            "commission_members": [
                {
                    "id": m.id,
                    "role": m.role.value,
                    "position_title": m.position_title,
                    "full_name": m.full_name,
                    "signed_at": m.signed_at.isoformat() if m.signed_at else None,
                    "signer_cert_serial": m.signer_cert_serial,
                    "signer_cert_owner": m.signer_cert_owner,
                    "signer_cert_valid_from": m.signer_cert_valid_from.isoformat() if m.signer_cert_valid_from else None,
                    "signer_cert_valid_to": m.signer_cert_valid_to.isoformat() if m.signer_cert_valid_to else None,
                }
                for m in sorted(proto.commission_members, key=lambda x: x.sort_order)
            ],
        }

    return {
        "id": cert.id,
        "status": status,
        "valid": status != "expired",
        "certificate_number": cert.certificate_number,
        "full_name": cert.full_name,
        "organization_name": cert.organization_name,
        "position": cert.position,
        "training_type": {
            "code": cert.training_type.code,
            "name_ru": cert.training_type.name_ru,
            "name_short": cert.training_type.name_short,
        } if cert.training_type else None,
        "course_variant": cert.course_variant,
        "course_name": cert.course_name,
        "course_short": cert.course_short,
        # Kept for backward-compat with older clients
        "training_type_short": cert.training_type.name_short if cert.training_type else None,
        "training_type_code": cert.training_type.code if cert.training_type else None,
        "issued_date": cert.issued_date,
        "valid_until": cert.valid_until,
        "protocol_number": protocol_number,
        "protocol": protocol_out,
        "signers": signers,
        "user_id": cert.user_id,
        "photo_url": photo_url,
    }


@public_router.get("/verify/{cert_id}/protocol")
async def verify_certificate_protocol(cert_id: UUID, db: DB):
    """Public, privacy-scoped protocol view for one certificate — header info
    plus only the participant row belonging to this certificate (never the
    full participant list, which would leak other workers' personal data)."""
    result = await db.execute(
        select(Certificate).where(Certificate.id == cert_id)
    )
    cert = result.scalar_one_or_none()
    if not cert or not cert.protocol_id:
        raise NotFoundError("Протокол не найден")

    proto_q = await db.execute(
        select(Protocol)
        .options(
            selectinload(Protocol.commission_members),
            selectinload(Protocol.organization),
            selectinload(Protocol.batch),
        )
        .where(Protocol.id == cert.protocol_id)
    )
    proto = proto_q.scalar_one_or_none()
    if not proto:
        raise NotFoundError("Протокол не найден")

    participant_row = None
    if cert.participant_id:
        part_q = await db.execute(
            select(ProtocolParticipant).where(ProtocolParticipant.id == cert.participant_id)
        )
        participant_row = part_q.scalar_one_or_none()

    return {
        "protocol_number": proto.protocol_number,
        "exam_date": proto.exam_date,
        "check_type": proto.check_type.value if proto.check_type else None,
        "order_number": proto.order_number,
        "order_date": proto.order_date,
        "cert_signer_name": proto.cert_signer_name,
        "cert_signer_title": proto.cert_signer_title,
        "legal_basis": proto.legal_basis,
        "regulatory_docs": proto.regulatory_docs,
        "organization_name": proto.organization.name if proto.organization else (proto.batch.name if proto.batch else None),
        "training_type_code": cert.training_type.code if cert.training_type else None,
        "course_variant": proto.course_variant,
        "commission_members": [
            {
                "id": m.id,
                "role": m.role.value,
                "position_title": m.position_title,
                "full_name": m.full_name,
                "signed_at": m.signed_at.isoformat() if m.signed_at else None,
                "signer_cert_serial": m.signer_cert_serial,
                "signer_cert_owner": m.signer_cert_owner,
                "signer_cert_valid_from": m.signer_cert_valid_from.isoformat() if m.signer_cert_valid_from else None,
                "signer_cert_valid_to": m.signer_cert_valid_to.isoformat() if m.signer_cert_valid_to else None,
            }
            for m in sorted(proto.commission_members, key=lambda x: x.sort_order)
        ],
        "participant": {
            "full_name": participant_row.full_name,
            "organization_name": participant_row.organization_name,
            "position": participant_row.position,
            "education": participant_row.education,
            "result": participant_row.result.value if participant_row.result else None,
        } if participant_row else None,
    }

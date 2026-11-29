import os
from uuid import UUID
from typing import Optional
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, Query, Response, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, func

from app.api.pagination import paged
from app.api.deps import CurrentSuperAdmin as CurrentAdmin, CurrentViewerAdmin, org_scope_id, DB
from app.models.user import User
from app.core.security import hash_password, normalize_login
from app.core.exceptions import NotFoundError, ConflictError
from app.core.config import settings
from app.services.users.factory import UserFactoryService

router = APIRouter()
public_router = APIRouter()

_PHOTO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
_PHOTO_MIME_PREFIXES = ("image/jpeg", "image/png", "image/webp", "image/gif")


class UserOut(BaseModel):
    id: UUID
    login: str
    full_name: str
    organization_id: Optional[UUID]
    position_raw: Optional[str]
    personnel_number: Optional[str] = None
    education: Optional[str] = None
    is_active: bool
    plain_password: Optional[str] = None
    # Путь на диске сервера — нужен только для вычисления photo_url, наружу не отдаём.
    photo_path: Optional[str] = Field(default=None, exclude=True)
    photo_url: Optional[str] = None

    @model_validator(mode='after')
    def _set_photo_url(self) -> 'UserOut':
        if self.photo_path and not self.photo_url:
            self.photo_url = f"/api/v1/users/{self.id}/photo"
        return self

    class Config:
        from_attributes = True


class ResetPasswordRequest(BaseModel):
    new_password: str


class CreateUserRequest(BaseModel):
    full_name: str
    position_raw: Optional[str] = None
    education: Optional[str] = None
    organization_name: Optional[str] = None  # free-text; looked up or created
    organization_id: Optional[UUID] = None   # fallback if ID is known
    login: Optional[str] = None       # omit to auto-generate
    password: Optional[str] = None    # omit to auto-generate
    personnel_number: Optional[str] = None


async def _ensure_personnel_number_free(db, org_id, pn, exclude_user_id=None):
    """Табельный № уникален внутри организации (ПСП)."""
    if not (org_id and pn):
        return
    q = select(User).where(User.organization_id == org_id, User.personnel_number == pn)
    if exclude_user_id:
        q = q.where(User.id != exclude_user_id)
    holder = (await db.execute(q.limit(1))).scalar_one_or_none()
    if holder:
        raise ConflictError(f"Табельный № {pn} в этой организации уже у сотрудника «{holder.full_name}»")


@router.post("", response_model=UserOut, status_code=201)
async def create_user(data: CreateUserRequest, db: DB, admin: CurrentAdmin):
    from app.services.users.matching import get_or_create_org, clean_personnel_number

    # Организация: по id, иначе по названию (в корпоративной установке —
    # только из справочника, без автосоздания).
    org_id = data.organization_id
    if not org_id and data.organization_name and data.organization_name.strip():
        org = await get_or_create_org(db, data.organization_name, allow_create=settings.ORG_AUTO_CREATE)
        if not org:
            raise HTTPException(status_code=422, detail=f"Организации «{data.organization_name.strip()}» нет в справочнике")
        org_id = org.id

    pn = clean_personnel_number(data.personnel_number) if org_id else None
    await _ensure_personnel_number_free(db, org_id, pn)

    # If custom login provided, check uniqueness
    if data.login is not None:
        data.login = normalize_login(data.login) or None
    if data.login:
        existing = await db.execute(select(User.id).where(func.lower(User.login) == data.login))
        if existing.first():
            raise ConflictError("Логин уже занят")

    factory = UserFactoryService(db)
    if data.login:
        plain = data.password or factory.generate_password()
        user = User(
            login=data.login,
            password_hash=hash_password(plain),
            plain_password=plain,
            full_name=data.full_name.strip(),
            normalized_full_name=factory.normalize_full_name(data.full_name),
            organization_id=org_id,
            position_raw=data.position_raw,
            education=data.education,
            personnel_number=pn,
        )
        db.add(user)
        await db.flush()
    else:
        user, plain = await factory.create_user(
            full_name=data.full_name,
            organization_id=org_id,
            position_raw=data.position_raw,
            personnel_number=pn,
        )
        user.plain_password = plain
        user.education = data.education
        if data.password:
            user.password_hash = hash_password(data.password)
            user.plain_password = data.password
            plain = data.password

    await db.commit()
    await db.refresh(user)
    return user


@router.get("/count")
async def count_users(db: DB, admin: CurrentViewerAdmin):
    q = select(func.count()).select_from(User)
    org_id = org_scope_id(admin)
    if org_id:
        q = q.where(User.organization_id == org_id)
    result = await db.execute(q)
    return {"count": result.scalar()}


@router.get("", response_model=list[UserOut])
async def list_users(
    db: DB,
    admin: CurrentViewerAdmin,
    search: Optional[str] = Query(None),
    organization_id: Optional[UUID] = Query(None),
    is_active: Optional[bool] = Query(None),
    response: Response = None,
    skip: int = 0,
    limit: int = 50,
):
    q = select(User)
    if search and search.strip():
        s = search.strip()
        # ФИО, логин или табельный номер.
        q = q.where(
            User.normalized_full_name.ilike(f"%{s.lower()}%")
            | (func.lower(User.login) == s.lower())
            | (User.personnel_number == s)
        )
    # An org viewer is always scoped to their own organization — ignore
    # whatever the client asked for, never trust a client-supplied org filter
    # for access control.
    org_id = org_scope_id(admin)
    if org_id:
        q = q.where(User.organization_id == org_id)
    elif organization_id:
        q = q.where(User.organization_id == organization_id)
    if is_active is not None:
        q = q.where(User.is_active == is_active)
    q = q.order_by(User.full_name, User.id)
    out = [UserOut.model_validate(u) for u in await paged(db, q, response, skip, limit)]
    if org_id:
        # Наблюдатель только смотрит: пароли сотрудников ему не отдаём,
        # иначе он может войти под сотрудником и пройти тест за него.
        for u in out:
            u.plain_password = None
    return out


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = None
    is_active: Optional[bool] = None
    position_raw: Optional[str] = None
    education: Optional[str] = None
    new_password: Optional[str] = None
    personnel_number: Optional[str] = None  # "" — очистить
    organization_name: Optional[str] = None  # перевод в другую организацию (ПСП)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: UUID, data: UpdateUserRequest, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("Пользователь не найден")
    if data.full_name is not None:
        user.full_name = data.full_name
        user.normalized_full_name = data.full_name.strip().lower()
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.position_raw is not None:
        user.position_raw = data.position_raw
    if data.education is not None:
        user.education = data.education
    if data.organization_name and data.organization_name.strip():
        # Раньше поле приходило с формы, но молча игнорировалось.
        from app.services.users.matching import get_or_create_org
        org = await get_or_create_org(db, data.organization_name, allow_create=settings.ORG_AUTO_CREATE)
        if not org:
            raise HTTPException(status_code=422, detail=f"Организации «{data.organization_name.strip()}» нет в справочнике")
        if org.id != user.organization_id:
            # Табельный № принадлежит организации: при переводе проверяем его в новой.
            new_pn = user.personnel_number if data.personnel_number is None else None
            await _ensure_personnel_number_free(db, org.id, new_pn, exclude_user_id=user.id)
            user.organization_id = org.id
    if data.personnel_number is not None:
        from app.services.users.matching import clean_personnel_number
        pn = clean_personnel_number(data.personnel_number)
        if pn and not user.organization_id:
            raise HTTPException(status_code=422, detail="Табельный № указывается вместе с организацией сотрудника")
        await _ensure_personnel_number_free(db, user.organization_id, pn, exclude_user_id=user.id)
        user.personnel_number = pn
    if data.new_password:
        user.password_hash = hash_password(data.new_password)
        user.plain_password = data.new_password
    return user


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: UUID, db: DB, admin: CurrentAdmin):
    """Permanently removes the account (login/password, course assignments,
    test attempts, uploaded documents). Certificates, protocol participation
    and medical exam records are kept for the historical/legal record — they
    just lose their link to a user account (see ondelete=SET NULL on those
    tables' user_id column)."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("Пользователь не найден")
    await db.delete(user)


@router.post("/{user_id}/reset-password")
async def reset_password(user_id: UUID, body: ResetPasswordRequest, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("Пользователь не найден")
    user.password_hash = hash_password(body.new_password)
    user.plain_password = body.new_password
    return {"message": "Password updated"}


# ── Photo upload (admin) ──────────────────────────────────────────────────────

@router.post("/{user_id}/photo", status_code=200)
async def upload_user_photo(user_id: UUID, db: DB, admin: CurrentAdmin, photo: UploadFile = File(...)):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("Пользователь не найден")

    content = await photo.read()
    if len(content) > _PHOTO_MAX_BYTES:
        raise HTTPException(413, "Фото слишком большое (макс. 5 МБ)")

    mime = photo.content_type or ""
    if not any(mime.startswith(p) for p in _PHOTO_MIME_PREFIXES):
        raise HTTPException(415, "Недопустимый формат. Разрешены: JPEG, PNG, WEBP, GIF")

    # Store as {user_id}.{ext}
    ext_map = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
    ext = next((ext_map[k] for k in ext_map if mime.startswith(k)), "jpg")

    photo_dir = os.path.join(settings.STORAGE_LOCAL_PATH, "photos")
    os.makedirs(photo_dir, exist_ok=True)
    file_path = os.path.join(photo_dir, f"{user_id}.{ext}")

    # Remove old photo files for this user if extension differs
    for old_ext in ("jpg", "png", "webp", "gif"):
        old_path = os.path.join(photo_dir, f"{user_id}.{old_ext}")
        if old_path != file_path and os.path.exists(old_path):
            os.remove(old_path)

    import aiofiles
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    user.photo_path = file_path
    await db.commit()
    return {"photo_url": f"/api/v1/users/{user_id}/photo"}


# ── Public photo serving ──────────────────────────────────────────────────────

@public_router.get("/{user_id}/photo")
async def get_user_photo(user_id: UUID, db: DB):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.photo_path or not os.path.exists(user.photo_path):
        raise HTTPException(404, "Фото не найдено")

    # Detect content type from extension
    ext = os.path.splitext(user.photo_path)[1].lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                ".webp": "image/webp", ".gif": "image/gif"}
    media_type = mime_map.get(ext, "image/jpeg")
    return FileResponse(user.photo_path, media_type=media_type)

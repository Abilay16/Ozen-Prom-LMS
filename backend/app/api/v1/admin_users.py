"""Admin-users management: commission eligibility + position title."""
import uuid
import secrets
import string
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select, update, func

from app.api.deps import CurrentAdmin, CurrentSuperAdmin, DB
from app.core.exceptions import ConflictError
from app.core.security import hash_password, normalize_login
from app.models.user import AdminUser

router = APIRouter()


# ── Schemas ────────────────────────────────────────────────────────────────

class AdminUserOut(BaseModel):
    id: uuid.UUID
    login: str
    full_name: str
    email: Optional[str]
    is_active: bool
    is_superadmin: bool
    is_commission_eligible: bool
    is_default_chair: bool
    position_title: Optional[str]
    organization_id: Optional[uuid.UUID] = None
    is_org_viewer: bool = False

    model_config = {"from_attributes": True}


class AdminUserCreated(AdminUserOut):
    # Пароль, сгенерированный сервером, — отдаётся один раз при создании.
    # Раньше он нигде не показывался, и аккаунт без ручного пароля был
    # непригоден для входа.
    generated_password: Optional[str] = None


class AdminUserPatch(BaseModel):
    full_name: Optional[str] = None
    position_title: Optional[str] = None
    is_commission_eligible: Optional[bool] = None
    is_default_chair: Optional[bool] = None
    organization_id: Optional[uuid.UUID] = None
    is_org_viewer: Optional[bool] = None
    # False — отключить вход (сотрудник ушёл). Протоколы с его подписью остаются.
    is_active: Optional[bool] = None


class AdminUserCreate(BaseModel):
    full_name: str
    login: Optional[str] = None      # omit to auto-generate
    password: Optional[str] = None   # omit to auto-generate
    email: Optional[str] = None
    position_title: Optional[str] = None
    is_commission_eligible: bool = False
    # Администратор, который ещё и входит в комиссию (методист, начальник
    # центра). Без этого флага член комиссии — только подпись протоколов.
    is_superadmin: bool = False
    organization_id: Optional[uuid.UUID] = None
    is_org_viewer: bool = False


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.get("", response_model=list[AdminUserOut])
async def list_admin_users(
    db: DB,
    _admin: CurrentAdmin,  # all admins can list commission members
):
    result = await db.execute(
        select(AdminUser).where(AdminUser.is_active == True).order_by(AdminUser.full_name)
    )
    return result.scalars().all()


@router.post("", response_model=AdminUserCreated, status_code=201)
async def create_admin_user(
    data: AdminUserCreate,
    db: DB,
    admin: CurrentSuperAdmin,
):
    """Only superadmins can create admin accounts."""
    # Determine login
    if data.login and normalize_login(data.login):
        login = normalize_login(data.login)
        existing = await db.execute(select(AdminUser.id).where(func.lower(AdminUser.login) == login))
        if existing.first():
            raise ConflictError("Логин уже занят")
    else:
        from app.utils.transliteration import transliterate_name_to_login
        base = transliterate_name_to_login(data.full_name) or "admin"
        login = base
        for suffix in ('', '2', '3', '4', '5'):
            candidate = base + str(suffix) if suffix else base
            check = await db.execute(select(AdminUser).where(AdminUser.login == candidate))
            if not check.scalar_one_or_none():
                login = candidate
                break
        else:
            login = base + ''.join([secrets.choice(string.digits) for _ in range(4)])

    # Determine password
    if data.password:
        plain = data.password
    else:
        letters = [secrets.choice(string.ascii_lowercase) for _ in range(3)]
        digits = [secrets.choice(string.digits) for _ in range(3)]
        combo = letters + digits
        secrets.SystemRandom().shuffle(combo)
        plain = ''.join(combo)

    new_admin = AdminUser(
        login=login,
        password_hash=hash_password(plain),
        full_name=data.full_name.strip(),
        email=data.email,
        position_title=data.position_title,
        is_commission_eligible=data.is_commission_eligible,
        organization_id=data.organization_id,
        is_org_viewer=data.is_org_viewer,
        is_superadmin=data.is_superadmin and not data.is_org_viewer,
        is_active=True,
    )
    db.add(new_admin)
    await db.commit()
    await db.refresh(new_admin)
    out = AdminUserCreated.model_validate(new_admin)
    if not data.password:
        out.generated_password = plain
    return out


@router.patch("/{admin_user_id}", response_model=AdminUserOut)
async def patch_admin_user(
    admin_user_id: uuid.UUID,
    data: AdminUserPatch,
    db: DB,
    admin: CurrentSuperAdmin,
):
    au = await db.get(AdminUser, admin_user_id)
    if not au:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Администратор не найден")
    if data.is_active is False:
        if au.id == admin.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Нельзя отключить свой собственный аккаунт")
        au.is_active = False
        au.is_default_chair = False

    if data.full_name is not None:
        au.full_name = data.full_name
    if data.position_title is not None:
        au.position_title = data.position_title
    if data.is_commission_eligible is not None and data.is_commission_eligible != au.is_commission_eligible:
        # Флаг «в комиссии» у админа без is_superadmin означает «только
        # подпись». Галочка на странице «Комиссия» молча меняла роль:
        # методист терял права, а подписант без галочки становился админом.
        if data.is_commission_eligible and not au.is_org_viewer:
            au.is_superadmin = True   # админ остаётся админом
        elif not data.is_commission_eligible and not au.is_superadmin:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Это аккаунт только для подписи протоколов: без комиссии он получил бы права "
                       "администратора. Если человек больше не в комиссии — отключите ему вход.",
            )
        au.is_commission_eligible = data.is_commission_eligible
    if data.organization_id is not None:
        au.organization_id = data.organization_id
    if data.is_org_viewer is not None:
        au.is_org_viewer = data.is_org_viewer
    if data.is_default_chair is not None:
        if data.is_default_chair:
            # Only one default chair at a time — unset it on everyone else.
            await db.execute(
                update(AdminUser).where(AdminUser.id != au.id).values(is_default_chair=False)
            )
        au.is_default_chair = data.is_default_chair

    await db.commit()
    await db.refresh(au)
    return au

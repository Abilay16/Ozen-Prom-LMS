import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import select, func

from app.api.deps import DB
from app.core.security import (
    verify_password, create_access_token, create_refresh_token, decode_token, normalize_login,
)
from app.core.exceptions import UnauthorizedError
from app.models.user import User, AdminUser
from app.core import rate_limit

router = APIRouter()


class LoginRequest(BaseModel):
    login: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str
    user_id: str
    full_name: str
    is_commission: bool = False
    is_org_viewer: bool = False
    organization_id: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str


async def _find_learner_fallback(db, key: str):
    """Логины вида «ngdu1-1812»: набирают и «ngdu1 1812», «NGDU1_1812». И после
    перевода в другое ПСП пускает по прежнему логину, если его никому не
    отдали (old_logins)."""
    variants = [key]
    dashed = re.sub(r"[\s_./]+", "-", key).strip("-")
    if dashed != key:
        variants.append(dashed)
    for v in variants[1:]:
        u = (await db.execute(select(User).where(func.lower(User.login) == v).limit(1))).scalar_one_or_none()
        if u:
            return u
    for v in variants:
        found = (await db.execute(select(User).where(User.old_logins.any(v)).limit(2))).scalars().all()
        if len(found) == 1:
            return found[0]
    return None


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: DB):
    """Login for both admin and learner. Returns role in response."""
    if rate_limit.is_blocked(body.login):
        raise HTTPException(status_code=429, detail="Слишком много неудачных попыток входа. Подождите 15 минут.")

    # bcrypt — тяжёлая CPU-операция: в event loop она останавливала весь
    # бэкенд на время проверки; выносим в пул потоков.
    async def password_ok(hashed: str) -> bool:
        return await run_in_threadpool(verify_password, body.password, hashed)

    # Логин без учёта регистра. Сравниваем lower() с обеих сторон: раньше
    # логины сохранялись как набраны («Admin»), а вход искал «admin» —
    # и такой аккаунт не мог войти ни с каким паролем.
    key = normalize_login(body.login)

    # Try admin first
    result = await db.execute(
        select(AdminUser).where(func.lower(AdminUser.login) == key)
        .order_by((AdminUser.login == key).desc()).limit(1)
    )
    admin = result.scalar_one_or_none()
    if admin and admin.is_active and await password_ok(admin.password_hash):
        rate_limit.reset(body.login)
        # Save values before commit (expire_on_commit in some sessions would expire them)
        admin_id = str(admin.id)
        admin_full_name = admin.full_name
        is_commission = admin.is_commission_eligible and not admin.is_superadmin
        is_org_viewer = admin.is_org_viewer
        org_id = str(admin.organization_id) if admin.organization_id else None
        admin.last_login = datetime.now(timezone.utc)
        await db.commit()
        access = create_access_token(admin_id, {"role": "admin"})
        refresh = create_refresh_token(admin_id)
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            role="admin",
            user_id=admin_id,
            full_name=admin_full_name,
            is_commission=is_commission,
            is_org_viewer=is_org_viewer,
            organization_id=org_id,
        )

    # Try learner
    result = await db.execute(
        select(User).where(func.lower(User.login) == key)
        .order_by((User.login == key).desc()).limit(1)
    )
    user = result.scalar_one_or_none()
    if user is None:
        user = await _find_learner_fallback(db, key)
    if user and user.is_active and await password_ok(user.password_hash):
        rate_limit.reset(body.login)
        # Save values before commit
        user_id = str(user.id)
        user_full_name = user.full_name
        user.last_login = datetime.now(timezone.utc)
        await db.commit()
        access = create_access_token(user_id, {"role": "learner"})
        refresh = create_refresh_token(user_id)
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            role="learner",
            user_id=user_id,
            full_name=user_full_name,
        )

    rate_limit.register_failure(body.login)
    raise UnauthorizedError("Неверный логин или пароль")


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(body: RefreshRequest, db: DB):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise UnauthorizedError("Сессия истекла, войдите заново")

    user_id = payload.get("sub")

    # Check admin
    result = await db.execute(select(AdminUser).where(AdminUser.id == user_id))
    admin = result.scalar_one_or_none()
    if admin and admin.is_active:
        admin.last_login = datetime.now(timezone.utc)
        await db.commit()
        access = create_access_token(str(admin.id), {"role": "admin"})
        refresh = create_refresh_token(str(admin.id))
        is_commission = admin.is_commission_eligible and not admin.is_superadmin
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            role="admin",
            user_id=str(admin.id),
            full_name=admin.full_name,
            is_commission=is_commission,
            is_org_viewer=admin.is_org_viewer,
            organization_id=str(admin.organization_id) if admin.organization_id else None,
        )

    # Check learner
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user and user.is_active:
        user.last_login = datetime.now(timezone.utc)
        await db.commit()
        access = create_access_token(str(user.id), {"role": "learner"})
        refresh = create_refresh_token(str(user.id))
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            role="learner",
            user_id=str(user.id),
            full_name=user.full_name,
        )

    raise UnauthorizedError("Пользователь не найден или отключён")


@router.post("/logout")
async def logout():
    """Client should discard tokens. Stateless JWT."""
    return {"message": "Logged out successfully"}

"""Учётные записи сотрудников ӨМГ: логин «код ПСП-табельный».

Учётная запись создаётся при первом включении человека в поток и дальше живёт
вместе с ним: при переводе синхронизация переносит её на новую запись ASBR и
меняет логин на новый ПСП и табельный, а прежний логин тоже продолжает пускать.
"""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.asbr import AsbrEmployee
from app.models.organization import Organization
from app.models.user import User
from app.services.users.factory import UserFactoryService


class AccountError(Exception):
    pass


def make_login(code: str | None, number: str | None) -> str | None:
    if not code or not number:
        return None
    return f"{code.strip()}-{number.strip()}".lower()


async def claim_login(db: AsyncSession, login: str, owner: User | None) -> None:
    """Освободить логин для owner. Им может владеть только тот, кто сейчас
    числится в этом ПСП с этим табельным. Прежний владелец (уволен, а номер
    отдали новому человеку) получает запасной логин «…~2»; вход по самому
    логину ведёт уже к новому владельцу."""
    holder = (await db.execute(
        select(User).where(func.lower(User.login) == login.lower())
    )).scalar_one_or_none()
    if holder is None or holder is owner:
        return
    n = 2
    while True:
        alt = f"{login}~{n}"
        taken = (await db.execute(select(User.id).where(func.lower(User.login) == alt))).first()
        if not taken:
            break
        n += 1
    holder.login = alt
    await db.flush()


def remember_old_login(user: User, login: str) -> None:
    old = list(user.old_logins or [])
    if login and login not in old:
        old.append(login)
        user.old_logins = old[-10:]


async def free_personnel_number(db: AsyncSession, org_id, number: str | None, owner: User | None) -> None:
    """Табельный уникален в ПСП. Если он числится за другой учётной записью
    (человек ушёл, номер отдали новому) — снимаем его со старой."""
    if not org_id or not number:
        return
    others = (await db.execute(
        select(User).where(User.organization_id == org_id, User.personnel_number == number)
    )).scalars().all()
    changed = False
    for u in others:
        if u is not owner:
            u.personnel_number = None
            changed = True
    if changed:
        await db.flush()


def apply_employee(user: User, emp: AsbrEmployee) -> None:
    """Данные из ASBR — в учётную запись (кроме логина, им занимается вызывающий)."""
    user.asbr_employee_id = emp.employee_id
    user.full_name = emp.full_name
    user.normalized_full_name = UserFactoryService.normalize_full_name(emp.full_name)
    user.organization_id = emp.organization_id
    user.personnel_number = emp.employee_number
    user.position_raw = emp.position_name
    user.department = emp.department_name


async def ensure_account(db: AsyncSession, emp: AsbrEmployee) -> tuple[User, bool]:
    """Учётная запись сотрудника из справочника: существующая или новая.
    Возвращает (user, created). Пароль новой — в user.plain_password."""
    user = (await db.execute(
        select(User).where(User.asbr_employee_id == emp.employee_id)
    )).scalar_one_or_none()
    if user:
        return user, False

    org = await db.get(Organization, emp.organization_id) if emp.organization_id else None
    if org is None:
        raise AccountError(f"{emp.full_name}: ПСП не сопоставлено")

    # Заведён раньше вручную или из Excel — тот же ПСП и табельный.
    if emp.employee_number:
        user = (await db.execute(
            select(User).where(User.organization_id == org.id, User.personnel_number == emp.employee_number,
                               User.asbr_employee_id.is_(None))
        )).scalar_one_or_none()
        if user:
            apply_employee(user, emp)
            await db.flush()
            return user, False

    login = make_login(org.login_code, emp.employee_number)
    if not login:
        raise AccountError(f"{emp.full_name}: у ПСП «{org.name}» не задан код для логинов"
                           if emp.employee_number else f"{emp.full_name}: в ASBR нет табельного номера")
    await claim_login(db, login, None)
    await free_personnel_number(db, org.id, emp.employee_number, None)
    password = UserFactoryService.generate_password()
    user = User(login=login, password_hash=hash_password(password), plain_password=password,
                full_name=emp.full_name, normalized_full_name="")
    apply_employee(user, emp)
    db.add(user)
    await db.flush()
    return user, True

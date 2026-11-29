"""
Общие правила для импорта из Excel и ручного добавления в поток:
поиск/создание организации и поиск уже существующего сотрудника.
"""
import re

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization
from app.models.user import User


def clean_org_name(name: str | None) -> str:
    return " ".join((name or "").split())


# Кавычки всех видов и пробелы не различают организации:
# «НГДУ-1», "НГДУ-1", НГДУ - 1 — одно и то же.
_ORG_NOISE = r'[«»"“”„‟\'`\s]'


def _org_key(name: str) -> str:
    return re.sub(_ORG_NOISE, "", (name or "").lower().replace("ё", "е"))


def _org_key_sql(col):
    return func.regexp_replace(func.replace(func.lower(col), "ё", "е"), _ORG_NOISE, "", "g")


async def find_org(db: AsyncSession, name: str | None) -> Organization | None:
    """Организация по полному или краткому названию (без учёта регистра,
    кавычек и пробелов). Действующие — в приоритете."""
    key = _org_key(clean_org_name(name))
    if not key:
        return None
    return (await db.execute(
        select(Organization)
        .where(or_(_org_key_sql(Organization.name) == key, _org_key_sql(Organization.short_name) == key))
        .order_by(Organization.is_active.desc(), Organization.created_at)
        .limit(1)
    )).scalar_one_or_none()


async def get_or_create_org(db: AsyncSession, name: str | None, allow_create: bool = True) -> Organization | None:
    """Найти организацию; если нет — создать (allow_create) или вернуть None.
    В корпоративной установке справочник ПСП фиксирован: незнакомое название
    в файле — это опечатка, и новую «организацию» из неё заводить нельзя."""
    name = clean_org_name(name)
    if not name:
        return None
    org = await find_org(db, name)
    if org or not allow_create:
        return org
    org = Organization(name=name, is_active=True)
    db.add(org)
    await db.flush()
    return org


def clean_personnel_number(raw) -> str | None:
    """«2321», « 2321 », «2321.0» (Excel) → «2321»; пусто → None."""
    s = "".join(str(raw or "").split())
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s[:32] or None


async def find_existing_user(
    db: AsyncSession, normalized_full_name: str, organization_id, personnel_number: str | None = None,
) -> User | None:
    """Тот же человек:
    1) та же организация и тот же табельный номер — даже если ФИО в файле
       написано иначе (опечатка, сменил фамилию);
    2) иначе то же ФИО в той же организации — если у найденного нет другого
       табельного номера (другой номер = другой человек, просто тёзка).
       Найденному без номера номер из файла дописывается.

    Если организация неизвестна, совпадением считаем только сотрудника тоже
    без организации. Раньше без организации искали по ФИО во всей базе — и
    новый «Ахметов Нурлан» склеивался с однофамильцем из чужой компании.
    """
    pn = clean_personnel_number(personnel_number)
    if pn and organization_id:
        by_number = (await db.execute(
            select(User).where(User.organization_id == organization_id, User.personnel_number == pn).limit(1)
        )).scalar_one_or_none()
        if by_number:
            return by_number

    q = select(User).where(User.normalized_full_name == normalized_full_name)
    if organization_id:
        q = q.where(User.organization_id == organization_id)
    else:
        q = q.where(User.organization_id.is_(None))
    by_name = (await db.execute(q.order_by(User.created_at).limit(1))).scalar_one_or_none()
    if by_name and pn:
        if by_name.personnel_number and by_name.personnel_number != pn:
            return None  # тёзка с другим табельным номером
        if not by_name.personnel_number and organization_id:
            by_name.personnel_number = pn
    return by_name

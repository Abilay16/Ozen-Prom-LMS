"""Сотрудники ӨМГ из ASBR — корпоративная установка.

Справочник для набора потоков, синхронизация с отчётом, сопоставление
ПСП ↔ код логина и ручное решение по переводам, которые не узнались сами.
"""
import re
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, CurrentAdmin, CurrentSuperAdmin
from app.core.config import settings
from app.models.asbr import AsbrEmployee, AsbrSyncRun
from app.models.assignment import UserCourseAssignment
from app.models.batch import TrainingBatch
from app.models.organization import Organization
from app.models.user import User
from app.services.asbr.accounts import AccountError, ensure_account
from app.services.asbr.names import clean_number, name_key
from app.services.asbr.sync import RELINK_WINDOW, SyncBusy, _move_to, run_sync
from app.core.exceptions import NotFoundError

router = APIRouter()


def _require_enabled():
    if not settings.asbr_enabled:
        raise HTTPException(status_code=404, detail="Синхронизация с ASBR в этой установке не включена")


def _run_out(r: AsbrSyncRun | None, with_report=False) -> dict | None:
    if r is None:
        return None
    out = {"id": str(r.id), "started_at": r.started_at, "finished_at": r.finished_at, "trigger": r.trigger,
           "status": r.status, "stats": r.stats, "error": r.error}
    if with_report:
        out["report"] = r.report or {}
    return out


# ─── Состояние и запуск ──────────────────────────────────────────────────────

@router.get("/status")
async def status(db: DB, admin: CurrentAdmin):
    _require_enabled()
    runs = (await db.execute(select(AsbrSyncRun).order_by(AsbrSyncRun.started_at.desc()).limit(10))).scalars().all()
    last_ok = next((r for r in runs if r.status == "ok"), None)
    if last_ok is None:
        last_ok = (await db.execute(select(AsbrSyncRun).where(AsbrSyncRun.status == "ok")
                                    .order_by(AsbrSyncRun.started_at.desc()).limit(1))).scalar_one_or_none()

    emp_counts = dict((await db.execute(
        select(AsbrEmployee.organization_id, func.count()).where(AsbrEmployee.is_active.is_(True))
        .group_by(AsbrEmployee.organization_id)
    )).all())
    acc_counts = dict((await db.execute(
        select(User.organization_id, func.count()).where(User.asbr_employee_id.is_not(None), User.is_active.is_(True))
        .group_by(User.organization_id)
    )).all())
    orgs = (await db.execute(select(Organization).where(Organization.asbr_company_id.is_not(None))
                             .order_by(Organization.name))).scalars().all()
    return {
        "sync_hour": settings.ASBR_SYNC_HOUR,
        "last": _run_out(runs[0] if runs else None, with_report=True),
        "last_ok": _run_out(last_ok),
        "runs": [_run_out(r) for r in runs],
        "employees": sum(emp_counts.values()),
        "accounts": sum(acc_counts.values()),
        "review": len(await _review_items(db)),
        "organizations": [{
            "id": str(o.id), "name": o.name, "login_code": o.login_code, "asbr_company_id": o.asbr_company_id,
            "employees": emp_counts.get(o.id, 0), "accounts": acc_counts.get(o.id, 0),
        } for o in orgs],
    }


@router.post("/sync")
async def sync_now(db: DB, admin: CurrentSuperAdmin):
    _require_enabled()
    try:
        run = await run_sync(db, "manual")
    except SyncBusy:
        raise HTTPException(status_code=409, detail="Синхронизация уже идёт — подождите минуту")
    return _run_out(run, with_report=True)


@router.get("/runs/{run_id}")
async def get_run(run_id: UUID, db: DB, admin: CurrentAdmin):
    run = await db.get(AsbrSyncRun, run_id)
    if not run:
        raise NotFoundError("Запуск не найден")
    return _run_out(run, with_report=True)


class OrgCode(BaseModel):
    login_code: str


@router.patch("/organizations/{org_id}")
async def set_login_code(org_id: UUID, body: OrgCode, db: DB, admin: CurrentSuperAdmin):
    """Код ПСП для новых логинов. Уже выданные логины не меняются."""
    org = await db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Организация не найдена")
    code = body.login_code.strip().lower()
    if not re.fullmatch(r"[a-z0-9]{2,12}", code):
        raise HTTPException(status_code=422, detail="Код — 2–12 латинских букв и цифр, без пробелов и дефисов")
    taken = (await db.execute(select(Organization.name).where(
        func.lower(Organization.login_code) == code, Organization.id != org_id))).scalar_one_or_none()
    if taken:
        raise HTTPException(status_code=409, detail=f"Код «{code}» уже у «{taken}»")
    org.login_code = code
    return {"id": str(org.id), "login_code": code}


# ─── Справочник для набора потока ────────────────────────────────────────────

def _emp_out(e: AsbrEmployee, user: User | None, in_batch: bool = False) -> dict:
    return {
        "employee_id": e.employee_id, "full_name": e.full_name, "employee_number": e.employee_number,
        "organization_id": str(e.organization_id) if e.organization_id else None,
        "organization": e.organization.name if e.organization else None,
        "department": e.department_name, "position": e.position_name,
        "user": {"id": str(user.id), "login": user.login, "is_active": user.is_active} if user else None,
        "in_batch": in_batch,
    }


async def _decorate(db, emps: list[AsbrEmployee], batch_id: UUID | None) -> list[dict]:
    ids = [e.employee_id for e in emps]
    users = {u.asbr_employee_id: u for u in (await db.execute(
        select(User).where(User.asbr_employee_id.in_(ids)))).scalars().all()} if ids else {}
    in_batch = set()
    if batch_id and users:
        in_batch = set((await db.execute(
            select(UserCourseAssignment.user_id).where(
                UserCourseAssignment.batch_id == batch_id,
                UserCourseAssignment.user_id.in_([u.id for u in users.values()])))).scalars().all())
    return [_emp_out(e, users.get(e.employee_id), users.get(e.employee_id) is not None
                     and users[e.employee_id].id in in_batch) for e in emps]


@router.get("/employees")
async def list_employees(
    db: DB, admin: CurrentAdmin,
    organization_id: UUID | None = None, department: str | None = None, search: str = "",
    batch_id: UUID | None = None, offset: int = 0, limit: int = Query(100, le=1000),
):
    _require_enabled()
    from sqlalchemy.orm import selectinload
    q = select(AsbrEmployee).where(AsbrEmployee.is_active.is_(True))
    if organization_id:
        q = q.where(AsbrEmployee.organization_id == organization_id)
    if department:
        q = q.where(AsbrEmployee.department_name == department)
    s = search.strip()
    if s:
        if re.search(r"\d", s):  # табельный (бывает и с буквами: КК00000250)
            q = q.where(AsbrEmployee.employee_number.ilike(f"{clean_number(s)}%"))
        else:
            for word in name_key(s).split():
                q = q.where(AsbrEmployee.normalized_name.contains(word))
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar()
    emps = (await db.execute(q.options(selectinload(AsbrEmployee.organization))
                             .order_by(AsbrEmployee.normalized_name).offset(offset).limit(limit))).scalars().all()
    return {"total": total, "items": await _decorate(db, emps, batch_id)}


@router.get("/departments")
async def list_departments(db: DB, admin: CurrentAdmin, organization_id: UUID):
    _require_enabled()
    rows = (await db.execute(
        select(AsbrEmployee.department_name, func.count()).where(
            AsbrEmployee.is_active.is_(True), AsbrEmployee.organization_id == organization_id,
            AsbrEmployee.department_name.is_not(None))
        .group_by(AsbrEmployee.department_name).order_by(AsbrEmployee.department_name)
    )).all()
    return [{"name": n, "count": c} for n, c in rows]


class Resolve(BaseModel):
    organization_id: UUID
    text: str
    batch_id: UUID | None = None


@router.post("/employees/resolve")
async def resolve_numbers(body: Resolve, db: DB, admin: CurrentAdmin):
    """Список табельных (из письма, из Excel — через пробел, запятую, столбиком)
    → сотрудники выбранного ПСП."""
    _require_enabled()
    from sqlalchemy.orm import selectinload
    tokens = []
    for t in re.split(r"[\s,;]+", body.text):
        n = clean_number(t)
        if n and n not in tokens:
            tokens.append(n)
    if len(tokens) > 2000:
        raise HTTPException(status_code=422, detail="Не больше 2000 номеров за раз")
    emps = (await db.execute(
        select(AsbrEmployee).options(selectinload(AsbrEmployee.organization)).where(
            AsbrEmployee.is_active.is_(True), AsbrEmployee.organization_id == body.organization_id,
            func.upper(AsbrEmployee.employee_number).in_([t.upper() for t in tokens]))
    )).scalars().all() if tokens else []
    by_num = {e.employee_number.upper(): e for e in emps}
    found = [by_num[t.upper()] for t in tokens if t.upper() in by_num]
    return {"items": await _decorate(db, found, body.batch_id),
            "not_found": [t for t in tokens if t.upper() not in by_num]}


class AddToBatch(BaseModel):
    employee_ids: list[int]


@router.post("/batches/{batch_id}/add")
async def add_to_batch(batch_id: UUID, body: AddToBatch, db: DB, admin: CurrentSuperAdmin):
    """Включить сотрудников из справочника в поток. Учётная запись создаётся
    при первом включении (логин «код ПСП-табельный»), дальше — та же."""
    _require_enabled()
    from app.api.v1.batches import add_users_to_batch
    batch = await db.get(TrainingBatch, batch_id)
    if not batch:
        raise NotFoundError("Поток не найден")
    if len(body.employee_ids) > 2000:
        raise HTTPException(status_code=422, detail="Не больше 2000 человек за раз")
    emps = (await db.execute(select(AsbrEmployee).where(
        AsbrEmployee.employee_id.in_(body.employee_ids), AsbrEmployee.is_active.is_(True)))).scalars().all()
    users, created, errors = [], 0, []
    for e in emps:
        try:
            async with db.begin_nested():
                u, new = await ensure_account(db, e)
        except AccountError as err:
            errors.append(str(err))
            continue
        created += new
        users.append(u)
    result = await add_users_to_batch(db, batch, users)
    return {**result, "created": created, "errors": errors,
            "not_found": len(set(body.employee_ids)) - len(emps)}


# ─── Переводы, которые не узнались сами ─────────────────────────────────────

async def _review_items(db) -> list[dict]:
    """Учётные записи, чья запись в ASBR пропала недавно, а работающих с тем же
    ФИО без учётной записи несколько (тёзки) — или один, но на него
    претендуют двое."""
    from sqlalchemy.orm import selectinload
    cutoff = datetime.now(timezone.utc) - RELINK_WINDOW
    gone = (await db.execute(
        select(User, AsbrEmployee).join(AsbrEmployee, AsbrEmployee.employee_id == User.asbr_employee_id)
        .where(AsbrEmployee.is_active.is_(False), AsbrEmployee.gone_at >= cutoff)
    )).all()
    if not gone:
        return []
    linked = select(User.asbr_employee_id).where(User.asbr_employee_id.is_not(None))
    keys = {name_key(u.full_name) for u, _ in gone}
    cands: dict[str, list] = {}
    for e in (await db.execute(
        select(AsbrEmployee).options(selectinload(AsbrEmployee.organization)).where(
            AsbrEmployee.is_active.is_(True), AsbrEmployee.normalized_name.in_(keys),
            AsbrEmployee.employee_id.not_in(linked))
    )).scalars().all():
        cands.setdefault(e.normalized_name, []).append(e)
    org_names = dict((await db.execute(select(Organization.id, Organization.name))).all())
    out = []
    for u, old in gone:
        found = [c for c in cands.get(name_key(u.full_name), []) if c.employee_id > old.employee_id]
        if not found:
            continue
        out.append({
            "user_id": str(u.id), "full_name": u.full_name, "login": u.login, "is_active": u.is_active,
            "was": {"organization": org_names.get(old.organization_id), "employee_number": old.employee_number,
                    "department": old.department_name, "position": old.position_name, "gone_at": old.gone_at},
            "candidates": [_emp_out(c, None) for c in sorted(found, key=lambda c: c.employee_id)],
        })
    # Один кандидат и он только у этого человека — это переносит сама
    # синхронизация; здесь остаются только спорные.
    claims: dict[int, int] = {}
    for it in out:
        for c in it["candidates"]:
            claims[c["employee_id"]] = claims.get(c["employee_id"], 0) + 1
    return [it for it in out if len(it["candidates"]) > 1 or claims[it["candidates"][0]["employee_id"]] > 1]


@router.get("/review")
async def review(db: DB, admin: CurrentAdmin):
    _require_enabled()
    return await _review_items(db)


class Decide(BaseModel):
    employee_id: int | None = None   # None — «уволен, ни один из них»


@router.post("/review/{user_id}")
async def decide(user_id: UUID, body: Decide, db: DB, admin: CurrentSuperAdmin):
    _require_enabled()
    user = await db.get(User, user_id)
    if not user:
        raise NotFoundError("Сотрудник не найден")
    if body.employee_id is None:
        user.asbr_employee_id = None
        user.is_active = False
        return {"user_id": str(user.id), "is_active": False}
    emp = await db.get(AsbrEmployee, body.employee_id)
    if not emp or not emp.is_active:
        raise HTTPException(status_code=422, detail="Этого сотрудника нет среди работающих")
    other = (await db.execute(select(User.full_name).where(
        User.asbr_employee_id == emp.employee_id, User.id != user.id))).scalar_one_or_none()
    if other:
        raise HTTPException(status_code=409, detail=f"Эта запись ASBR уже связана с «{other}»")
    orgs = {o.id: o for o in (await db.execute(select(Organization))).scalars().all()}
    await _move_to(db, user, emp, orgs)
    user.is_active = True
    await db.flush()
    return {"user_id": str(user.id), "login": user.login, "is_active": True}


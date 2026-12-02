"""Синхронизация справочника сотрудников ӨМГ с ASBR.

Раз в сутки и по кнопке:
1. Организации из настройки ASBR_COMPANIES (17 ПСП АО) — создаются, если нет.
2. Работающие по каждой — в asbr_employees. Кого больше нет в списке —
   помечается ушедшим.
3. Учётные записи, связанные с работающими, получают свежие ФИО, ПСП,
   табельный, должность и отдел. Если сменились ПСП или табельный — и логин.
4. Перевод: диспетчеры удаляют запись и заводят новую. Если связанной записи
   больше нет, а среди работающих ровно один новый человек с тем же ФИО (ещё
   без учётной записи, заведён позже старой записи, не позже 60 дней после
   ухода) — учётная запись переносится на него. Тёзки — на решение админу.
   Никого похожего — учётная запись отключается (уволен); вернётся — включится.

Защита: если ASBR отдал заметно меньше людей, чем было, синхронизация
останавливается и ничего не меняет — сбой у них не должен отключить всех.
"""
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.asbr import AsbrEmployee, AsbrSyncRun
from app.models.organization import Organization
from app.models.user import User
from app.services.asbr.accounts import (apply_employee, claim_login, free_personnel_number, make_login,
                                        remember_old_login)
from app.services.asbr.client import AsbrClient, AsbrError
from app.services.asbr.names import clean_full_name, clean_number, clean_text, name_key
from app.services.users.matching import find_org

log = logging.getLogger(__name__)

LOCK_KEY = 7_314_001
RELINK_WINDOW = timedelta(days=60)
MIN_KEEP_SHARE = 0.8      # отдали меньше 80% от прежнего — не верим
REPORT_LIMIT = 300


class SyncBusy(Exception):
    pass


def _where(org: Organization | None, number: str | None) -> str:
    return f"{org.name if org else '—'} №{number or '—'}"


async def ensure_organizations(db: AsyncSession) -> dict[int, Organization]:
    orgs: dict[int, Organization] = {}
    for cid, (code, name) in settings.asbr_companies().items():
        org = (await db.execute(
            select(Organization).where(Organization.asbr_company_id == cid)
        )).scalar_one_or_none()
        if org is None:
            org = await find_org(db, name)
            if org is not None and org.asbr_company_id is None:
                org.asbr_company_id = cid
            else:
                org = Organization(name=name, short_name=name, asbr_company_id=cid, is_active=True)
                db.add(org)
            if not org.login_code:
                org.login_code = code
            await db.flush()
        orgs[cid] = org
    return orgs


async def _fetch(client: AsbrClient, orgs: dict[int, Organization]) -> dict[int, dict]:
    rows: dict[int, dict] = {}
    for cid, org in orgs.items():
        for it in await client.employees(cid):
            eid = it.get("employee_id")
            name = clean_full_name(it.get("full_name"))
            if not isinstance(eid, int) or not name:
                continue
            rows[eid] = {
                "employee_id": eid,
                "full_name": name[:255],
                "normalized_name": name_key(name)[:255],
                "employee_number": clean_number(it.get("employee_number")),
                "company_id": cid,
                "organization_id": org.id,
                "position_name": clean_text(it.get("position_name")),
                "department_name": clean_text(it.get("department_name")),
            }
    return rows


async def _check_plausible(db: AsyncSession, rows: dict[int, dict], orgs: dict[int, Organization]) -> None:
    prev = dict((await db.execute(
        select(AsbrEmployee.company_id, func.count()).where(AsbrEmployee.is_active.is_(True))
        .group_by(AsbrEmployee.company_id)
    )).all())
    now = defaultdict(int)
    for r in rows.values():
        now[r["company_id"]] += 1
    total_prev, total_now = sum(prev.values()), len(rows)
    if total_prev >= 100 and total_now < total_prev * MIN_KEEP_SHARE:
        raise AsbrError(f"ASBR отдал {total_now} работающих вместо {total_prev}. Синхронизация остановлена, "
                        f"чтобы не отключить людей по ошибке. Если сокращение настоящее — проверьте ASBR.")
    for cid, n in prev.items():
        if n >= 20 and now.get(cid, 0) == 0 and cid in orgs:
            raise AsbrError(f"ASBR не отдал ни одного сотрудника «{orgs[cid].name}» (было {n}). "
                            f"Синхронизация остановлена.")


async def _store(db: AsyncSession, rows: dict[int, dict], now: datetime) -> dict:
    prev = dict((await db.execute(select(AsbrEmployee.employee_id, AsbrEmployee.is_active))).all())
    values = list(rows.values())
    for i in range(0, len(values), 1000):
        chunk = values[i:i + 1000]
        stmt = insert(AsbrEmployee).values([{**v, "is_active": True, "first_seen_at": now, "last_seen_at": now}
                                            for v in chunk])
        ex = stmt.excluded
        await db.execute(stmt.on_conflict_do_update(
            index_elements=[AsbrEmployee.employee_id],
            set_={"full_name": ex.full_name, "normalized_name": ex.normalized_name,
                  "employee_number": ex.employee_number, "company_id": ex.company_id,
                  "organization_id": ex.organization_id, "position_name": ex.position_name,
                  "department_name": ex.department_name, "is_active": True,
                  "last_seen_at": now, "gone_at": None},
        ))
    gone = [eid for eid, active in prev.items() if active and eid not in rows]
    for i in range(0, len(gone), 1000):
        await db.execute(update(AsbrEmployee).where(AsbrEmployee.employee_id.in_(gone[i:i + 1000]))
                         .values(is_active=False, gone_at=now))
    return {
        "fetched": len(rows),
        "new": sum(1 for eid in rows if eid not in prev),
        "returned": sum(1 for eid in rows if prev.get(eid) is False),
        "gone": len(gone),
    }


async def _move_to(db: AsyncSession, user: User, emp: AsbrEmployee, orgs_by_id: dict) -> tuple[str, str] | None:
    """Перенести учётную запись на запись ASBR. Возвращает (было, стало), если
    сменились ПСП или табельный."""
    old_org, old_num = orgs_by_id.get(user.organization_id), user.personnel_number
    new_org = orgs_by_id.get(emp.organization_id)
    moved = (user.organization_id, user.personnel_number) != (emp.organization_id, emp.employee_number)
    if moved:
        await free_personnel_number(db, emp.organization_id, emp.employee_number, user)
        old_login = make_login(old_org.login_code if old_org else None, old_num)
        new_login = make_login(new_org.login_code if new_org else None, emp.employee_number)
        # Логин меняем, только если он был выдан по ПСП и табельному (его не
        # задавали вручную).
        if new_login and old_login and user.login.lower() == old_login and new_login != old_login:
            await claim_login(db, new_login, user)
            remember_old_login(user, user.login)
            user.login = new_login
    apply_employee(user, emp)
    if moved:
        await db.flush()
        return _where(old_org, old_num), _where(new_org, emp.employee_number)
    return None


async def _sync_accounts(db: AsyncSession, now: datetime) -> tuple[dict, dict]:
    orgs_by_id = {o.id: o for o in (await db.execute(select(Organization))).scalars().all()}
    users = (await db.execute(select(User).where(User.asbr_employee_id.is_not(None)))).scalars().all()
    if not users:
        return {"updated": 0, "moved": 0, "relinked": 0, "deactivated": 0, "reactivated": 0, "review": 0}, {}
    linked_ids = {u.asbr_employee_id for u in users}
    emps = {e.employee_id: e for e in (await db.execute(
        select(AsbrEmployee).where(AsbrEmployee.employee_id.in_(linked_ids))
    )).scalars().all()}

    stats = defaultdict(int)
    report: dict[str, list] = defaultdict(list)

    gone_users = []
    for u in users:
        e = emps.get(u.asbr_employee_id)
        if e is None or not e.is_active:
            gone_users.append(u)
            continue
        before = (u.full_name, u.position_raw, u.department)
        change = await _move_to(db, u, e, orgs_by_id)
        if not u.is_active:
            u.is_active = True
            stats["reactivated"] += 1
            report["reactivated"].append({"user_id": str(u.id), "full_name": u.full_name, "login": u.login})
        if change:
            stats["moved"] += 1
            report["moved"].append({"user_id": str(u.id), "full_name": u.full_name, "from": change[0],
                                    "to": change[1], "login": u.login})
        elif before != (u.full_name, u.position_raw, u.department):
            stats["updated"] += 1

    if gone_users:
        # Кандидаты на перевод: работающие без учётной записи, по ФИО.
        keys = {name_key(u.full_name) for u in gone_users}
        cands = defaultdict(list)
        for e in (await db.execute(
            select(AsbrEmployee).where(AsbrEmployee.is_active.is_(True), AsbrEmployee.normalized_name.in_(keys),
                                       AsbrEmployee.employee_id.not_in(linked_ids))
        )).scalars().all():
            cands[e.normalized_name].append(e)

        plans = []
        claims = defaultdict(int)
        for u in gone_users:
            old = emps.get(u.asbr_employee_id)
            gone_at = old.gone_at if old and old.gone_at else now
            fresh = now - gone_at <= RELINK_WINDOW
            found = [c for c in cands.get(name_key(u.full_name), []) if c.employee_id > u.asbr_employee_id] \
                if fresh else []
            plans.append((u, found))
            if len(found) == 1:
                claims[found[0].employee_id] += 1

        for u, found in plans:
            if len(found) == 1 and claims[found[0].employee_id] == 1:
                change = await _move_to(db, u, found[0], orgs_by_id)
                was_inactive = not u.is_active
                u.is_active = True
                stats["relinked"] += 1
                report["relinked"].append({
                    "user_id": str(u.id), "full_name": u.full_name,
                    "from": change[0] if change else "", "to": change[1] if change else "",
                    "login": u.login, "old_logins": list(u.old_logins or []), "was_inactive": was_inactive})
            elif not found:
                if u.is_active:
                    u.is_active = False
                    stats["deactivated"] += 1
                    report["deactivated"].append({
                        "user_id": str(u.id), "full_name": u.full_name,
                        "was": _where(orgs_by_id.get(u.organization_id), u.personnel_number)})
            else:
                stats["review"] += 1
        await db.flush()

    for k in report:
        report[k] = report[k][:REPORT_LIMIT]
    return {k: stats.get(k, 0) for k in ("updated", "moved", "relinked", "deactivated", "reactivated",
                                          "review")}, dict(report)


async def run_sync(db: AsyncSession, trigger: str, client: AsbrClient | None = None) -> AsbrSyncRun:
    """Синхронизация целиком. Сбой — запись в журнале со статусом failed, данные
    не меняются. Параллельный запуск (два воркера, кнопка во время ночной) —
    SyncBusy."""
    got = (await db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY})).scalar()
    if not got:
        raise SyncBusy()
    now = datetime.now(timezone.utc)
    run = AsbrSyncRun(trigger=trigger, status="running", started_at=now)
    try:
        async with db.begin_nested():
            orgs = await ensure_organizations(db)
            async with (client or AsbrClient()) as c:
                rows = await _fetch(c, orgs)
            await _check_plausible(db, rows, orgs)
            stats = await _store(db, rows, now)
            acc, report = await _sync_accounts(db, now)
        run.status = "ok"
        run.stats = {**stats, **acc, "companies": len(orgs)}
        run.report = report
    except AsbrError as e:
        run.status, run.error = "failed", str(e)
    except Exception as e:  # noqa: BLE001 — в журнал, чтобы админ увидел
        log.exception("ASBR sync failed")
        run.status, run.error = "failed", f"Внутренняя ошибка: {type(e).__name__}: {e}"[:2000]
    run.finished_at = datetime.now(timezone.utc)
    db.add(run)
    await db.flush()
    log.info("ASBR sync %s: %s %s", trigger, run.status, run.stats or run.error)
    return run


# ─── Расписание ──────────────────────────────────────────────────────────────

LOCAL_TZ = timezone(timedelta(hours=5))


async def maybe_run_scheduled(session_factory) -> AsbrSyncRun | None:
    """Ночной запуск: после ASBR_SYNC_HOUR по местному времени, раз в сутки.
    Если сегодня автоматический запуск уже был (успешный или нет) — пропуск."""
    now_local = datetime.now(LOCAL_TZ)
    if now_local.hour < settings.ASBR_SYNC_HOUR:
        return None
    day_start = now_local.replace(hour=settings.ASBR_SYNC_HOUR, minute=0, second=0, microsecond=0)
    async with session_factory() as db:
        done = (await db.execute(
            select(AsbrSyncRun.id).where(AsbrSyncRun.trigger == "auto", AsbrSyncRun.started_at >= day_start)
        )).first()
        if done:
            return None
        try:
            run = await run_sync(db, "auto")
        except SyncBusy:
            return None
        await db.commit()
        return run

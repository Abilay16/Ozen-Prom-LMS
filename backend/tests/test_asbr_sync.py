"""Сотрудники ӨМГ из ASBR: синхронизация, логины «ПСП-табельный», переводы
(в ASBR запись удаляют и заводят новую), увольнения, тёзки, защита от сбоя."""
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.asbr import AsbrEmployee
from app.models.batch import BatchStatus, TrainingBatch
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.user import User
from app.services.asbr import sync as sync_module
from app.services.asbr.client import AsbrClient
from tests.conftest import make_admin


def auth(token):
    return {"Authorization": f"Bearer {token}"}


class FakeAsbr:
    """Справочник ASBR в памяти: {company_id: [сотрудники]}."""

    def __init__(self):
        self.companies = {8: [], 7: [], 44: []}  # НГДУ-1, УОС-2, подрядчик (не загружаем)
        self.next_id = 100
        self.calls = []

    def hire(self, cid, name, number, dept="Цех №1", pos="Оператор"):
        self.next_id += 1
        self.companies[cid].append({"employee_id": self.next_id, "full_name": name, "employee_number": number,
                                    "position_name": pos, "company_name": str(cid), "department_name": dept})
        return self.next_id

    def remove(self, eid):
        for lst in self.companies.values():
            lst[:] = [e for e in lst if e["employee_id"] != eid]

    def handler(self, request: httpx.Request):
        assert request.headers["X-API-Key"] == "test-key"
        self.calls.append(request.url.path)
        if request.url.path.endswith("/companies"):
            return httpx.Response(200, json={"items": [{"company_id": c, "company_name": str(c)}
                                                       for c in self.companies]})
        p = request.url.params
        items = self.companies[int(p["company_id"])]
        off, lim = int(p["offset"]), int(p["limit"])
        return httpx.Response(200, json={"total": len(items), "items": items[off:off + lim]})


@pytest.fixture
def asbr(monkeypatch):
    fake = FakeAsbr()
    monkeypatch.setattr(settings, "ASBR_API_URL", "http://asbr.test/api/v1/mobile")
    monkeypatch.setattr(settings, "ASBR_API_KEY", "test-key")
    monkeypatch.setattr(settings, "ASBR_COMPANIES", "8=ngdu1=НГДУ-1,7=uos2=УОС-2")
    monkeypatch.setattr(sync_module, "AsbrClient",
                        lambda: AsbrClient(transport=httpx.MockTransport(fake.handler)))
    return fake


async def _sync(http, token, ok=True):
    r = await http.post("/api/v1/admin/asbr/sync", headers=auth(token))
    assert r.status_code == 200, r.text
    run = r.json()
    if ok:
        assert run["status"] == "ok", run
    return run


async def _batch(db):
    d = Discipline(id=uuid4(), code=f"D{uuid4().hex[:4]}", name="БиОТ")
    db.add(d)
    await db.flush()
    db.add(Course(id=uuid4(), discipline_id=d.id, name="БиОТ общий"))
    b = TrainingBatch(id=uuid4(), name="Поток", status=BatchStatus.completed, discipline_ids=[str(d.id)])
    db.add(b)
    await db.commit()
    return type("B", (), {"id": b.id})   # только id: _user() сбрасывает сессию


async def _login(http, login, password):
    return await http.post("/api/v1/auth/login", json={"login": login, "password": password})


async def _user(db, eid=None, uid=None):
    db.expire_all()
    q = select(User).where(User.asbr_employee_id == eid) if eid else select(User).where(User.id == uid)
    return (await db.execute(q)).scalar_one_or_none()


async def test_sync_loads_only_chosen_psp_and_creates_account_on_first_batch(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    e1 = asbr.hire(8, "Cариев  Орынбасар Басбаевич", "1812.0")   # латинская C, «.0» из Excel
    asbr.hire(7, "Иванов Иван Иванович", "455")
    asbr.hire(44, "Подрядчик Пётр", "1")

    run = await _sync(http, token)
    assert run["stats"]["fetched"] == 2 and run["stats"]["new"] == 2
    status = (await http.get("/api/v1/admin/asbr/status", headers=auth(token))).json()
    assert {o["name"]: o["login_code"] for o in status["organizations"]} == {"НГДУ-1": "ngdu1", "УОС-2": "uos2"}
    assert status["employees"] == 2 and status["accounts"] == 0   # учётные записи — только при наборе

    found = (await http.get("/api/v1/admin/asbr/employees", params={"search": "сариев"},
                            headers=auth(token))).json()
    assert found["total"] == 1 and found["items"][0]["full_name"] == "Сариев Орынбасар Басбаевич"
    assert found["items"][0]["employee_number"] == "1812" and found["items"][0]["user"] is None

    batch = await _batch(db)
    r = await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token),
                        json={"employee_ids": [e1]})
    assert r.json()["created"] == 1 and r.json()["added"] == 1, r.text
    u = await _user(db, e1)
    assert u.login == "ngdu1-1812" and u.department == "Цех №1" and u.personnel_number == "1812"
    assert (await _login(http, "NGDU1 1812", u.plain_password)).status_code == 200

    # Повторное обучение — та же учётная запись.
    batch2 = await _batch(db)
    r = await http.post(f"/api/v1/admin/asbr/batches/{batch2.id}/add", headers=auth(token),
                        json={"employee_ids": [e1]})
    assert r.json()["created"] == 0 and r.json()["added"] == 1
    assert (await db.execute(select(User))).scalars().all().__len__() == 1


async def test_resolve_pasted_numbers(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    asbr.hire(8, "Первый Сотрудник", "10")
    asbr.hire(8, "Второй Сотрудник", "КК00000250")
    asbr.hire(7, "Чужой Пср", "11")
    await _sync(http, token)
    org = next(o for o in (await http.get("/api/v1/admin/asbr/status", headers=auth(token))).json()["organizations"]
               if o["login_code"] == "ngdu1")
    r = (await http.post("/api/v1/admin/asbr/employees/resolve", headers=auth(token), json={
        "organization_id": org["id"], "text": "10\nкк00000250, 11 999"})).json()
    assert [i["full_name"] for i in r["items"]] == ["Первый Сотрудник", "Второй Сотрудник"]
    assert r["not_found"] == ["11", "999"]


async def test_transfer_recreated_record_keeps_account(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    old = asbr.hire(8, "Джумабаев Русланбек Айапбергенович", "1812")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [old]})
    u = await _user(db, old)
    password, uid = u.plain_password, u.id

    # Перевод: диспетчер удалил запись в НГДУ-1 и завёл новую в УОС-2.
    asbr.remove(old)
    new = asbr.hire(7, "ДЖУМАБАЕВ Русланбек Айапбергенович", "455", dept="Цех №3")
    run = await _sync(http, token)
    assert run["stats"]["relinked"] == 1
    rel = run["report"]["relinked"][0]
    assert rel["from"] == "НГДУ-1 №1812" and rel["to"] == "УОС-2 №455" and rel["login"] == "uos2-455"

    u = await _user(db, uid=uid)
    assert u.asbr_employee_id == new and u.login == "uos2-455" and u.department == "Цех №3"
    assert u.old_logins == ["ngdu1-1812"] and u.is_active
    assert (await _login(http, "uos2-455", password)).status_code == 200
    assert (await _login(http, "ngdu1-1812", password)).status_code == 200   # прежний тоже пускает


async def test_dismissal_and_return(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    eid = asbr.hire(8, "Уходящий Сотрудник", "77")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [eid]})
    uid = (await _user(db, eid)).id

    asbr.remove(eid)
    run = await _sync(http, token)
    assert run["stats"]["deactivated"] == 1
    assert not (await _user(db, uid=uid)).is_active

    # Диспетчер завёл заново через неделю — учётная запись вернулась.
    new = asbr.hire(8, "Уходящий Сотрудник", "77")
    run = await _sync(http, token)
    assert run["stats"]["relinked"] == 1
    u = await _user(db, uid=uid)
    assert u.is_active and u.asbr_employee_id == new and u.login == "ngdu1-77" and not u.old_logins


async def test_namesakes_go_to_review(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    eid = asbr.hire(8, "Ахметов Нурлан", "5")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [eid]})
    uid = (await _user(db, eid)).id

    asbr.remove(eid)
    a = asbr.hire(7, "Ахметов Нурлан", "600")
    asbr.hire(7, "Ахметов Нурлан", "601")
    run = await _sync(http, token)
    assert run["stats"]["relinked"] == 0 and run["stats"]["review"] == 1
    assert (await _user(db, uid=uid)).is_active          # не отключаем — скорее всего, перевод

    items = (await http.get("/api/v1/admin/asbr/review", headers=auth(token))).json()
    assert len(items) == 1 and len(items[0]["candidates"]) == 2
    assert items[0]["was"]["employee_number"] == "5"
    r = await http.post(f"/api/v1/admin/asbr/review/{uid}", headers=auth(token), json={"employee_id": a})
    assert r.json()["login"] == "uos2-600"
    assert (await http.get("/api/v1/admin/asbr/review", headers=auth(token))).json() == []


async def test_old_record_namesake_is_not_a_transfer(http, db, asbr):
    """Тёзка, работавший и раньше (EmployeeID меньше ушедшего), — не перевод."""
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    asbr.hire(7, "Сериков Ерлан", "300")
    eid = asbr.hire(8, "Сериков Ерлан", "9")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [eid]})
    uid = (await _user(db, eid)).id
    asbr.remove(eid)
    run = await _sync(http, token)
    assert run["stats"]["relinked"] == 0 and run["stats"]["deactivated"] == 1
    assert not (await _user(db, uid=uid)).is_active


async def test_number_reused_after_dismissal(http, db, asbr):
    """Табельный уволенного отдали новому — новый получает логин, у старой
    учётной записи запасной."""
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    old = asbr.hire(8, "Старый Работник", "1812")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [old]})
    old_uid = (await _user(db, old)).id
    asbr.remove(old)
    new = asbr.hire(8, "Новый Работник", "1812")
    await _sync(http, token)
    r = await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token),
                        json={"employee_ids": [new]})
    assert r.json()["created"] == 1, r.text
    assert (await _user(db, new)).login == "ngdu1-1812"
    prev = await _user(db, uid=old_uid)
    assert prev.login == "ngdu1-1812~2" and prev.personnel_number is None and not prev.is_active


async def test_asbr_outage_changes_nothing(http, db, asbr):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    for i in range(120):
        asbr.hire(8, f"Сотрудник Номер{i}", str(i))
    await _sync(http, token)
    asbr.companies[8] = asbr.companies[8][:10]   # ASBR отдал огрызок
    run = await _sync(http, token, ok=False)
    assert run["status"] == "failed" and "остановлена" in run["error"]
    db.expire_all()
    active = (await db.execute(select(AsbrEmployee).where(AsbrEmployee.is_active.is_(True)))).scalars().all()
    assert len(active) == 120


async def test_scheduled_sync_runs_once_a_day(db, engine, asbr, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    asbr.hire(8, "Ночной Сотрудник", "1")
    monkeypatch.setattr(settings, "ASBR_SYNC_HOUR", 0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    first = await sync_module.maybe_run_scheduled(factory)
    assert first is not None and first.status == "ok"
    assert await sync_module.maybe_run_scheduled(factory) is None


async def test_disabled_without_key(http, db, monkeypatch):
    monkeypatch.setattr(settings, "ASBR_API_KEY", "")
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    assert (await http.get("/api/v1/admin/asbr/status", headers=auth(token))).status_code == 404
    cfg = (await http.get("/api/v1/public/config")).json()
    assert cfg["asbr_enabled"] is False



async def test_credentials_export_per_psp(http, db, asbr):
    import io
    from openpyxl import load_workbook
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    a = asbr.hire(8, "Первый Нгду", "1", dept="Цех №5")
    b = asbr.hire(7, "Второй Уос", "2")
    await _sync(http, token)
    batch = await _batch(db)
    await http.post(f"/api/v1/admin/asbr/batches/{batch.id}/add", headers=auth(token), json={"employee_ids": [a, b]})
    org = next(o for o in (await http.get("/api/v1/admin/asbr/status", headers=auth(token))).json()["organizations"]
               if o["login_code"] == "ngdu1")
    r = await http.get("/api/v1/admin/exports/logins-passwords", headers=auth(token),
                       params={"batch_id": str(batch.id), "organization_id": org["id"]})
    rows = list(load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 1
    assert rows[0][1] == "Первый Нгду" and rows[0][3] == "ngdu1-1" and rows[0][6] == "Цех №5"

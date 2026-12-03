"""Категория потока (ИТР / рабочие): у ИТР и рабочих разные курсы, всем в
потоке назначается курс категории потока — должность не важна."""
from uuid import uuid4

from sqlalchemy import select

from app.core.security import hash_password
from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.user import User
from tests.conftest import make_admin


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _setup(db):
    d = Discipline(id=uuid4(), code=f"B{uuid4().hex[:4]}", name="БиОТ")
    db.add(d)
    await db.flush()
    itr = Course(id=uuid4(), discipline_id=d.id, name="БиОТ ИТР", target_positions="", staff_category="itr")
    wrk = Course(id=uuid4(), discipline_id=d.id, name="БиОТ Рабочие", target_positions="", staff_category="workers")
    users = [User(id=uuid4(), login=f"u{uuid4().hex[:6]}", password_hash=hash_password("x"), full_name=n,
                  normalized_full_name=n.lower(), position_raw=p)
             for n, p in [("Инженер Один", "Инженер"), ("Слесарь Два", "Слесарь-ремонтник")]]
    db.add_all([itr, wrk, *users])
    await db.commit()
    # Только id: _courses() сбрасывает сессию, а ленивая загрузка в async нельзя.
    ids = lambda o: type("R", (), {"id": o.id})  # noqa: E731
    return ids(d), ids(itr), ids(wrk), [ids(u) for u in users]


async def _courses(db, batch_id):
    db.expire_all()
    rows = (await db.execute(select(UserCourseAssignment).where(UserCourseAssignment.batch_id == batch_id))).scalars()
    return {a.course_id for a in rows}


async def test_batch_category_picks_course_regardless_of_position(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    d, itr, wrk, users = await _setup(db)
    r = await http.post("/api/v1/admin/batches", headers=auth(token),
                        json={"discipline_ids": [str(d.id)], "staff_category": "itr"})
    assert r.json()["staff_category"] == "itr"
    bid = r.json()["id"]
    r = await http.post(f"/api/v1/admin/batches/{bid}/add-users", headers=auth(token),
                        json={"user_ids": [str(u.id) for u in users]})
    assert r.json()["added"] == 2
    assert await _courses(db, bid) == {itr.id}       # и слесарь — в ИТР-потоке курс ИТР

    # Сменили категорию — кто не начинал, переходит на курс рабочих.
    r = await http.patch(f"/api/v1/admin/batches/{bid}", headers=auth(token), json={"staff_category": "workers"})
    assert r.json()["switched"] == 2
    assert await _courses(db, bid) == {wrk.id}


async def test_started_course_is_not_switched(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    d, itr, wrk, users = await _setup(db)
    bid = (await http.post("/api/v1/admin/batches", headers=auth(token),
                           json={"discipline_ids": [str(d.id)], "staff_category": "workers"})).json()["id"]
    await http.post(f"/api/v1/admin/batches/{bid}/add-users", headers=auth(token),
                    json={"user_ids": [str(users[0].id)]})
    a = (await db.execute(select(UserCourseAssignment).where(UserCourseAssignment.batch_id == bid))).scalar_one()
    a.status = AssignmentStatus.in_progress
    await db.commit()
    r = await http.patch(f"/api/v1/admin/batches/{bid}", headers=auth(token), json={"staff_category": "itr"})
    assert r.json()["switched"] == 0
    assert await _courses(db, bid) == {wrk.id}


async def test_no_category_never_gets_other_category_course(http, db):
    """Поток без категории не получает «чей-то» курс: только курсы для всех.
    Нет такого — «нет курса», админ увидит и выберет категорию."""
    _, token = await make_admin(db, is_superadmin=True)
    d, itr, wrk, users = await _setup(db)
    bid = (await http.post("/api/v1/admin/batches", headers=auth(token),
                           json={"discipline_ids": [str(d.id)]})).json()["id"]
    r = await http.post(f"/api/v1/admin/batches/{bid}/add-users", headers=auth(token),
                        json={"user_ids": [str(users[0].id)]})
    assert r.json()["added"] == 0 and r.json()["no_course"] == ["Инженер Один"]

    common = Course(id=uuid4(), discipline_id=d.id, name="БиОТ общий", target_positions="")
    db.add(common)
    await db.commit()
    common = type("R", (), {"id": common.id})
    r = await http.post(f"/api/v1/admin/batches/{bid}/add-users", headers=auth(token),
                        json={"user_ids": [str(users[0].id)]})
    assert r.json()["added"] == 1
    assert await _courses(db, bid) == {common.id}


async def test_course_category_editable(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    d, itr, *_ = await _setup(db)
    r = await http.patch(f"/api/v1/admin/courses/{itr.id}", headers=auth(token), json={"staff_category": None})
    assert r.json()["staff_category"] is None
    r = await http.patch(f"/api/v1/admin/courses/{itr.id}", headers=auth(token), json={"staff_category": "boss"})
    assert r.status_code == 422

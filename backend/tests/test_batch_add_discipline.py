"""Добавление вида обучения в действующий поток: люди получают курс
с прежними логинами, без нового потока."""
from uuid import uuid4

from sqlalchemy import select

from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.import_row import ImportRow, ImportRowStatus
from app.models.user import User
from app.core.security import hash_password
from tests.conftest import make_admin, make_batch_with_users


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _discipline(db, name, positions=None, active=True):
    d = Discipline(id=uuid4(), code=f"D_{uuid4().hex[:4]}", name=name, is_active=active)
    db.add(d)
    await db.flush()
    if positions is not None:
        db.add(Course(id=uuid4(), discipline_id=d.id, name=f"{name} курс", target_positions=positions))
        await db.flush()
    return d


async def test_add_discipline_assigns_course_to_batch_members(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    batch, users, _ = await make_batch_with_users(db, [AssignmentStatus.passed, AssignmentStatus.assigned])
    users[0].position_raw = "Водитель"
    users[1].position_raw = "Инженер"
    # Пришёл импортом, но курса в исходной дисциплине не нашлось.
    orphan = User(id=uuid4(), login=f"u_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                  full_name="Без Курса", normalized_full_name="без курса", position_raw="Водитель")
    db.add(orphan)
    await db.flush()
    db.add(ImportRow(batch_id=batch.id, row_number=3, raw_data={}, status=ImportRowStatus.manual_review,
                     user_id=orphan.id))
    ptm = await _discipline(db, "ПТМ", positions="водитель")
    await db.commit()
    logins = {u.id: u.login for u in [*users, orphan]}

    r = await http.post(f"/api/v1/admin/batches/{batch.id}/disciplines", headers=auth(token),
                        json={"discipline_ids": [str(ptm.id)]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["added"] == ["ПТМ"]
    assert body["people"] == 3 and body["assigned"] == 2
    assert body["no_course"] == ["Сотрудник 2 — ПТМ"]  # инженеру курса ПТМ нет

    got = set((await db.execute(select(UserCourseAssignment.user_id).where(
        UserCourseAssignment.batch_id == batch.id, UserCourseAssignment.discipline_id == ptm.id))).scalars())
    assert got == {users[0].id, orphan.id}
    for u in (await db.execute(select(User).where(User.id.in_(logins)))).scalars():
        assert u.login == logins[u.id]  # логины прежние

    detail = (await http.get(f"/api/v1/admin/batches/{batch.id}", headers=auth(token))).json()
    assert "ПТМ" in detail["discipline_names"]

    # Повторно ту же — нечего добавлять.
    again = await http.post(f"/api/v1/admin/batches/{batch.id}/disciplines", headers=auth(token),
                            json={"discipline_ids": [str(ptm.id)]})
    assert again.status_code == 422


async def test_add_discipline_rejects_archived(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    batch, _, _ = await make_batch_with_users(db, [AssignmentStatus.assigned])
    old = await _discipline(db, "Старая", positions="", active=False)
    await db.commit()
    r = await http.post(f"/api/v1/admin/batches/{batch.id}/disciplines", headers=auth(token),
                        json={"discipline_ids": [str(old.id)]})
    assert r.status_code == 422


async def test_add_discipline_needs_full_admin(http, db):
    _, token = await make_admin(db, is_commission_eligible=True)  # только подпись
    batch, _, _ = await make_batch_with_users(db, [AssignmentStatus.assigned])
    d = await _discipline(db, "ГО", positions="")
    await db.commit()
    r = await http.post(f"/api/v1/admin/batches/{batch.id}/disciplines", headers=auth(token),
                        json={"discipline_ids": [str(d.id)]})
    assert r.status_code == 403

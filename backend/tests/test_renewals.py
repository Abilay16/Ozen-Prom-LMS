"""«Продление»: кому пора обучаться повторно, и поток из выбранных."""
from datetime import date, timedelta, datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models.assignment import UserCourseAssignment
from app.models.certificate import Certificate
from app.models.organization import Organization
from app.models.user import User
from tests.conftest import make_admin, make_training_type
from tests.test_batch_import import _batch_with_course, auth


async def _worker(db, org, name, pn=None, position="Оператор"):
    u = User(id=uuid4(), login=f"w{uuid4().hex[:6]}", password_hash="x", full_name=name,
             normalized_full_name=name.lower(), organization_id=org.id, personnel_number=pn,
             position_raw=position, is_active=True)
    db.add(u)
    await db.flush()
    return u


def _cert(user, tt, issued, valid):
    return Certificate(id=uuid4(), certificate_number=f"C-{uuid4().hex[:8]}", user_id=user.id,
                       training_type_id=tt.id, full_name=user.full_name, issued_date=issued, valid_until=valid)


async def test_renewals_uses_latest_certificate_and_window(http, db):
    today = date.today()
    org = Organization(id=uuid4(), name="НГДУ-1", is_active=True)
    db.add(org)
    await db.flush()
    tt = await make_training_type(db, code=f"biot_{uuid4().hex[:4]}")
    soon = await _worker(db, org, "Скоро Истекает", "1")
    renewed = await _worker(db, org, "Уже Продлил", "2")
    far = await _worker(db, org, "Ещё Долго", "3")
    expired = await _worker(db, org, "Уже Истёк", "4")
    db.add_all([
        _cert(soon, tt, today - timedelta(days=340), today + timedelta(days=25)),
        # старое истекло, но есть новое на год — в список не попадает
        _cert(renewed, tt, today - timedelta(days=700), today - timedelta(days=335)),
        _cert(renewed, tt, today - timedelta(days=30), today + timedelta(days=335)),
        _cert(far, tt, today - timedelta(days=100), today + timedelta(days=265)),
        _cert(expired, tt, today - timedelta(days=380), today - timedelta(days=15)),
    ])
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()

    data = (await http.get("/api/v1/admin/renewals", params={"within_days": 60}, headers=auth(token))).json()
    names = [i["user"]["full_name"] for i in data["items"]]
    assert names == ["Уже Истёк", "Скоро Истекает"]  # по сроку, истёкшие первыми
    assert data["items"][0]["days_left"] == -15
    assert data["by_organization"][0] == {"organization_name": "НГДУ-1", "expired": 1, "soon": 1, "enrolled": 0}


async def test_renewals_marks_enrolled_and_scopes_org_viewer(http, db):
    today = date.today()
    org1 = Organization(id=uuid4(), name="НГДУ-1", is_active=True)
    org2 = Organization(id=uuid4(), name="НГДУ-2", is_active=True)
    db.add_all([org1, org2])
    await db.flush()
    tt = await make_training_type(db, code=f"ptm_{uuid4().hex[:4]}")
    mine = await _worker(db, org1, "Свой Работник")
    other = await _worker(db, org2, "Чужой Работник")
    db.add_all([_cert(mine, tt, today - timedelta(days=360), today + timedelta(days=5)),
                _cert(other, tt, today - timedelta(days=360), today + timedelta(days=5))])
    batch = await _batch_with_course(db)
    from app.models.course import Course
    course = (await db.execute(select(Course).limit(1))).scalars().first()
    db.add(UserCourseAssignment(user_id=mine.id, course_id=course.id, discipline_id=course.discipline_id,
                                batch_id=batch.id, assigned_at=datetime.now(timezone.utc)))
    _, viewer = await make_admin(db, organization_id=org1.id, is_org_viewer=True)
    await db.commit()

    data = (await http.get("/api/v1/admin/renewals", headers=auth(viewer))).json()
    assert [i["user"]["full_name"] for i in data["items"]] == ["Свой Работник"]
    assert data["items"][0]["enrolled_batch"]["id"] == str(batch.id)


async def test_add_existing_users_to_batch(http, db):
    org = Organization(id=uuid4(), name="НГДУ-1", is_active=True)
    db.add(org)
    await db.flush()
    a = await _worker(db, org, "Первый Работник")
    b = await _worker(db, org, "Второй Работник")
    batch = await _batch_with_course(db)
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()

    url = f"/api/v1/admin/batches/{batch.id}/add-users"
    r1 = await http.post(url, headers=auth(token), json={"user_ids": [str(a.id), str(b.id)]})
    assert r1.status_code == 200, r1.text
    assert r1.json()["added"] == 2
    r2 = await http.post(url, headers=auth(token), json={"user_ids": [str(a.id)]})
    assert r2.json() == {"added": 0, "already": 1, "no_course": [], "not_found": 0}

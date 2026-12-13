"""Протокол по виду обучения из потока с несколькими дисциплинами."""
from uuid import uuid4

from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.batch import BatchStatus, TrainingBatch
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.protocol import CommissionRole, ParticipantResult, ProtocolParticipant
from app.models.user import User
from app.core.security import hash_password
from tests.conftest import make_admin, make_commission_member, make_protocol, make_training_type


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def test_import_takes_only_passed_of_protocol_discipline(http, db):
    admin, token = await make_admin(db, is_superadmin=True)
    code = f"tt{uuid4().hex[:6]}"
    tt = await make_training_type(db, code=code)
    biot = Discipline(id=uuid4(), code=code.upper(), name="БиОТ")
    go = Discipline(id=uuid4(), code=f"GO{uuid4().hex[:4]}", name="ГО")
    c_biot = Course(id=uuid4(), discipline_id=biot.id, name="БиОТ курс")
    c_go = Course(id=uuid4(), discipline_id=go.id, name="ГО курс")
    batch = TrainingBatch(id=uuid4(), name="Поток", status=BatchStatus.completed,
                          discipline_ids=[str(biot.id), str(go.id)])
    db.add_all([biot, go, c_biot, c_go, batch])
    await db.flush()

    def user(n):
        return User(id=uuid4(), login=f"u_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                    full_name=n, normalized_full_name=n.lower())
    ok, failed = user("Сдал БиОТ"), user("Не сдал БиОТ")
    db.add_all([ok, failed])
    await db.flush()
    for u, biot_status in ((ok, AssignmentStatus.passed), (failed, AssignmentStatus.failed)):
        db.add(UserCourseAssignment(user_id=u.id, course_id=c_biot.id, discipline_id=biot.id,
                                    batch_id=batch.id, status=biot_status))
        db.add(UserCourseAssignment(user_id=u.id, course_id=c_go.id, discipline_id=go.id,
                                    batch_id=batch.id, status=AssignmentStatus.passed))
    protocol = await make_protocol(db, admin, tt, batch)  # дисциплина не выбрана
    await db.commit()

    r = await http.post(f"/api/v1/admin/protocols/{protocol.id}/import-participants", headers=auth(token))
    assert r.status_code == 200, r.text
    parts = r.json()["protocol"]["participants"]
    assert [p["full_name"] for p in parts] == ["Сдал БиОТ"]
    assert parts[0]["result"] == "passed"


async def test_request_signatures_requires_results(http, db):
    admin, token = await make_admin(db, is_superadmin=True)
    protocol = await make_protocol(db, admin, await make_training_type(db, code=f"tt{uuid4().hex[:6]}"))
    await make_commission_member(db, protocol, admin, role=CommissionRole.chair)
    url = f"/api/v1/admin/protocols/{protocol.id}/request-signatures"
    await db.commit()

    r = await http.post(url, headers=auth(token))
    assert r.status_code == 400 and "нет участников" in r.text

    db.add(ProtocolParticipant(protocol_id=protocol.id, full_name="Без результата"))
    await db.commit()
    r = await http.post(url, headers=auth(token))
    assert r.status_code == 400 and "Без результата" in r.text

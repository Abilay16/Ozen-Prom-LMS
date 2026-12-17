"""ГПМ — курс под ПромБез: протокол по дисциплине потока, удостоверение
«ГПМ (Грузоподъемные механизмы)» с номером ГПМ-…, в кабинете и по QR."""
from datetime import date
from uuid import uuid4

from app.core.security import create_access_token, hash_password
from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.batch import BatchStatus, TrainingBatch
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.protocol import ParticipantResult, Protocol, ProtocolParticipant, ProtocolStatus
from app.models.user import User
from sqlalchemy import select
from tests.conftest import make_admin, make_training_type


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _setup(db):
    tt = await make_training_type(db, code="prombez")
    prom = Discipline(id=uuid4(), code="Пром", name="Промышленная безопасность")
    gpm = Discipline(id=uuid4(), code="Prombez", name="ГПМ (ПОПБЭГПМ)")
    db.add_all([prom, gpm])
    await db.flush()
    c_prom = Course(id=uuid4(), discipline_id=prom.id, name="ПромБез")
    c_gpm = Course(id=uuid4(), discipline_id=gpm.id, name="Правила ГПМ")
    batch = TrainingBatch(id=uuid4(), name="TestCom", status=BatchStatus.completed,
                          discipline_ids=[str(prom.id), str(gpm.id)])
    both = User(id=uuid4(), login=f"u_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                full_name="Айтуаров Кайрат Жаншаевич", normalized_full_name="айтуаров кайрат жаншаевич")
    only_prom = User(id=uuid4(), login=f"u_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                     full_name="Только Промбез", normalized_full_name="только промбез")
    db.add_all([c_prom, c_gpm, batch, both, only_prom])
    await db.flush()
    for u, c, d in [(both, c_prom, prom), (both, c_gpm, gpm), (only_prom, c_prom, prom)]:
        db.add(UserCourseAssignment(user_id=u.id, course_id=c.id, discipline_id=d.id, batch_id=batch.id,
                                    status=AssignmentStatus.passed))
    await db.flush()
    return tt, prom, gpm, batch, both, only_prom


async def test_gpm_protocol_and_certificate(http, db):
    admin, token = await make_admin(db, is_superadmin=True)
    tt, prom, gpm, batch, both, only_prom = await _setup(db)
    # Общий ПромБез этого потока уже оформлен (как протокол 304 на сайте).
    old = Protocol(id=uuid4(), protocol_number="304", training_type_id=tt.id, batch_id=batch.id,
                   exam_date=date(2026, 11, 25), status=ProtocolStatus.signed, created_by_id=admin.id)
    db.add(old)
    await db.flush()
    db.add_all([ProtocolParticipant(protocol_id=old.id, user_id=u.id, full_name=u.full_name,
                                    result=ParticipantResult.passed) for u in (both, only_prom)])
    await db.commit()

    r = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
        "protocol_number": "305", "training_type_id": str(tt.id), "batch_id": str(batch.id),
        "discipline_id": str(gpm.id), "exam_date": "2026-12-01"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["course_variant"] == "gpm"

    imp = await http.post(f"/api/v1/admin/protocols/{pid}/import-participants", headers=auth(token))
    assert imp.json()["names"] == ["Айтуаров Кайрат Жаншаевич"]  # только сдавшие ГПМ, несмотря на протокол 304

    listed = (await http.get("/api/v1/admin/protocols", headers=auth(token))).json()
    assert next(p for p in listed if p["id"] == pid)["course_variant"] == "gpm"

    # Подписан → выдаём удостоверение.
    proto = (await db.execute(select(Protocol).where(Protocol.id == pid))).scalar_one()
    proto.status = ProtocolStatus.signed
    part = (await db.execute(select(ProtocolParticipant).where(ProtocolParticipant.protocol_id == pid))).scalar_one()
    part.result = ParticipantResult.passed
    await db.commit()
    issued = await http.post(f"/api/v1/admin/protocols/{pid}/issue-certificates", headers=auth(token))
    assert issued.status_code == 200, issued.text

    learner = create_access_token(str(both.id), {"role": "learner"})
    mine = (await http.get("/api/v1/learner/certificates", headers=auth(learner))).json()
    assert len(mine) == 1 and mine[0]["course_variant"] == "gpm"
    assert mine[0]["certificate_number"].startswith("ГПМ-20261201-")
    detail = (await http.get(f"/api/v1/learner/certificates/{mine[0]['id']}", headers=auth(learner))).json()
    assert detail["course_name"] == "ГПМ (Грузоподъемные механизмы)"

    public = (await http.get(f"/api/v1/verify/{mine[0]['id']}")).json()
    assert public["course_name"] == "ГПМ (Грузоподъемные механизмы)"
    pub_proto = (await http.get(f"/api/v1/verify/{mine[0]['id']}/protocol")).json()
    assert pub_proto["course_variant"] == "gpm"
    # Казахский бланк на публичной странице выбирается по категории и сроку.
    assert {"staff_category", "validity_years_override"} <= pub_proto.keys()
    assert pub_proto["participant"]["full_name"] == "Айтуаров Кайрат Жаншаевич"
    assert pub_proto["participant"]["id"]


async def test_plain_prombez_protocol_has_no_variant(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    tt, prom, gpm, batch, *_ = await _setup(db)
    biot = await make_training_type(db, code="biot")
    await db.commit()
    for tt_id, disc, expected in [(tt.id, prom.id, None), (tt.id, None, None), (biot.id, gpm.id, None)]:
        r = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
            "protocol_number": "1", "training_type_id": str(tt_id), "exam_date": "2026-12-01",
            "discipline_id": str(disc) if disc else None})
        assert r.status_code == 201, r.text
        assert r.json()["course_variant"] is expected

    # Дисциплину можно сменить у черновика — курс пересчитывается.
    pid = r.json()["id"]
    r = await http.patch(f"/api/v1/admin/protocols/{pid}", headers=auth(token),
                         json={"training_type_id": str(tt.id)})
    assert r.json()["course_variant"] == "gpm"
    r = await http.patch(f"/api/v1/admin/protocols/{pid}", headers=auth(token), json={"discipline_id": None})
    assert r.json()["course_variant"] is None

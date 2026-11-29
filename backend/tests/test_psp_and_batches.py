"""
Корпоративные правила учёта: ПСП из справочника, человек = (ПСП, табельный №),
номер потока, повторное обучение (продление удостоверения через год).
"""
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, func

from app.core.config import settings
from app.models.assignment import UserCourseAssignment, AssignmentStatus
from app.models.organization import Organization
from app.models.protocol import Protocol, ProtocolParticipant, ParticipantResult
from app.models.user import User
from app.services.imports.parser import ImportParserService
from tests.conftest import make_admin, make_training_type
from tests.test_batch_import import _batch_with_course, _upload, _xlsx, auth


async def _psp(db, name, short=None):
    org = Organization(id=uuid4(), name=name, short_name=short, is_active=True)
    db.add(org)
    await db.flush()
    return org


def test_parser_reads_personnel_number_and_prefers_psp_column():
    path = _xlsx([
        ["№", "Таб. №", "ФИО", "Должность", "Организация", "ПСП"],
        [1, 2321, "Иванов Иван", "Оператор", "АО Озенмунайгаз", "НГДУ-1"],
    ])
    row = ImportParserService().parse_preview(path)["rows"][0]
    assert row["personnel_number"] in ("2321", "2321.0")
    assert row["organization"] == "НГДУ-1"


async def test_same_personnel_number_in_two_psp_are_two_people(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    await _psp(db, "НГДУ-1")
    await _psp(db, "НГДУ-2")
    batch = await _batch_with_course(db)
    _, token = await make_admin(db)
    await db.commit()

    await _upload(http, token, batch, [
        ["Таб. №", "ФИО", "Должность", "ПСП"],
        ["2321", "Иванов Иван", "Оператор", "НГДУ-1"],
        ["2321", "Петров Пётр", "Оператор", "«НГДУ-2»"],   # кавычки не мешают
    ])
    resp = await http.post(f"/api/v1/admin/batches/{batch.id}/confirm-import", headers=auth(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["summary"]["created"] == 2
    n = (await db.execute(select(func.count()).select_from(User).where(User.personnel_number == "2321"))).scalar()
    assert n == 2


async def test_personnel_number_matches_despite_name_typo(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    psp = await _psp(db, "НГДУ-1")
    worker = User(id=uuid4(), login="ivanov", password_hash="x", plain_password="abc123",
                  full_name="Иванов Иван Иванович", normalized_full_name="иванов иван иванович",
                  organization_id=psp.id, personnel_number="555", is_active=True)
    db.add(worker)
    batch = await _batch_with_course(db)
    _, token = await make_admin(db)
    await db.commit()

    await _upload(http, token, batch, [
        ["Табельный номер", "ФИО", "Должность", "ПСП"],
        ["555", "Иванов Иван Ивановичь", "Оператор", "НГДУ-1"],
    ])
    body = (await http.post(f"/api/v1/admin/batches/{batch.id}/confirm-import", headers=auth(token))).json()
    assert body["summary"]["duplicates"] == 1 and body["summary"]["created"] == 0
    # Прежний логин — в списке для раздачи.
    assert body["credentials"][0]["login"] == "ivanov" and body["credentials"][0]["existing"]
    a = (await db.execute(select(UserCourseAssignment).where(
        UserCourseAssignment.user_id == worker.id, UserCourseAssignment.batch_id == batch.id))).scalar_one()
    assert a.status == AssignmentStatus.assigned


async def test_namesakes_with_different_numbers_are_different_people(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    psp = await _psp(db, "НГДУ-1")
    db.add(User(id=uuid4(), login="ahmetov", password_hash="x", full_name="Ахметов Нурлан",
                normalized_full_name="ахметов нурлан", organization_id=psp.id,
                personnel_number="100", is_active=True))
    batch = await _batch_with_course(db)
    _, token = await make_admin(db)
    await db.commit()

    await _upload(http, token, batch, [
        ["Таб. №", "ФИО", "Должность", "ПСП"], ["200", "Ахметов Нурлан", "Слесарь", "НГДУ-1"]])
    body = (await http.post(f"/api/v1/admin/batches/{batch.id}/confirm-import", headers=auth(token))).json()
    assert body["summary"]["created"] == 1


async def test_unknown_psp_goes_to_review_when_auto_create_off(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    monkeypatch.setattr(settings, "ORG_AUTO_CREATE", False)
    await _psp(db, "Управление технологического транспорта", short="УТТ")
    batch = await _batch_with_course(db)
    _, token = await make_admin(db)
    await db.commit()

    await _upload(http, token, batch, [
        ["ФИО", "Должность", "ПСП"],
        ["Ким Ольга", "Инженер", "утт"],          # по краткому названию
        ["Ли Анна", "Инженер", "НГДУ-99"],        # опечатка/нет в справочнике
        ["Цой Виктор", "Инженер", ""],            # ПСП не указано
    ])
    body = (await http.post(f"/api/v1/admin/batches/{batch.id}/confirm-import", headers=auth(token))).json()
    assert body["summary"]["created"] == 1 and body["summary"]["manual_review"] == 2
    orgs = (await db.execute(select(func.count()).select_from(Organization))).scalar()
    assert orgs == 1  # «НГДУ-99» не завёлся


async def test_manual_add_existing_worker_to_new_batch(http, db):
    psp = await _psp(db, "НГДУ-1")
    worker = User(id=uuid4(), login="old", password_hash="x", plain_password="qwe123",
                  full_name="Старый Работник", normalized_full_name="старый работник",
                  organization_id=psp.id, personnel_number="77", is_active=True)
    db.add(worker)
    batch = await _batch_with_course(db)
    _, token = await make_admin(db)
    await db.commit()

    payload = {"full_name": "Старый Работник", "position": "Слесарь", "organization": "НГДУ-1", "personnel_number": "77"}
    first = await http.post(f"/api/v1/admin/batches/{batch.id}/add-user", headers=auth(token), json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["existing"] and first.json()["login"] == "old" and first.json()["password"] == "qwe123"
    again = await http.post(f"/api/v1/admin/batches/{batch.id}/add-user", headers=auth(token), json=payload)
    assert again.status_code == 409


async def test_batch_gets_number_and_auto_name(http, db):
    _, token = await make_admin(db)
    await db.commit()
    a = (await http.post("/api/v1/admin/batches", headers=auth(token), json={
        "start_date": "2026-12-01", "exam_date": "2026-12-03"})).json()
    b = (await http.post("/api/v1/admin/batches", headers=auth(token), json={"name": "  Мой  поток "})).json()
    assert b["number"] == a["number"] + 1
    assert a["code"] == f"П-{a['number']:04d}"
    assert "01.12–03.12.2026" in a["name"]
    assert b["name"] == "Мой поток"
    bad = await http.post("/api/v1/admin/batches", headers=auth(token), json={
        "start_date": "2026-12-05", "exam_date": "2026-12-01"})
    assert bad.status_code == 422


async def test_renewal_next_year_gets_into_new_protocol(http, db):
    """Сдал БиОТ в прошлом году (старый протокол) — в протокол нового потока
    попадает. Раньше «уже сдавал этот вид» исключало навсегда."""
    admin, token = await make_admin(db, is_superadmin=True)
    tt = await make_training_type(db, code=f"biot_{uuid4().hex[:4]}")
    psp = await _psp(db, "НГДУ-1")
    worker = User(id=uuid4(), login="renew", password_hash="x", full_name="Продлев Иван",
                  normalized_full_name="продлев иван", organization_id=psp.id, is_active=True)
    db.add(worker)
    old_batch = await _batch_with_course(db)
    new_batch = await _batch_with_course(db)
    old_protocol = Protocol(id=uuid4(), protocol_number="OLD-1", exam_date=date.today() - timedelta(days=365),
                            training_type_id=tt.id, batch_id=old_batch.id, created_by_id=admin.id)
    db.add(old_protocol)
    await db.flush()
    db.add(ProtocolParticipant(protocol_id=old_protocol.id, user_id=worker.id, full_name=worker.full_name,
                               result=ParticipantResult.passed, sort_order=0))
    # Нынешняя сдача в новом потоке.
    from app.models.course import Course
    course = (await db.execute(select(Course).limit(1))).scalars().first()
    db.add(UserCourseAssignment(user_id=worker.id, course_id=course.id, discipline_id=course.discipline_id,
                                batch_id=new_batch.id, status=AssignmentStatus.passed,
                                completed_at=datetime.now(timezone.utc)))
    new_protocol = Protocol(id=uuid4(), protocol_number="NEW-1", exam_date=date.today(),
                            training_type_id=tt.id, batch_id=new_batch.id, created_by_id=admin.id)
    db.add(new_protocol)
    await db.commit()

    resp = await http.post(f"/api/v1/admin/protocols/{new_protocol.id}/import-participants", headers=auth(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["added"] == 1 and resp.json()["skipped_already_certified"] == 0

    # А второй протокол на ту же сдачу — уже нет (защита от двойного оформления).
    dup = Protocol(id=uuid4(), protocol_number="NEW-2", exam_date=date.today(),
                   training_type_id=tt.id, batch_id=new_batch.id, created_by_id=admin.id)
    db.add(dup)
    await db.commit()
    # Отметим участника нового протокола как сдавшего.
    p = (await db.execute(select(ProtocolParticipant).where(ProtocolParticipant.protocol_id == new_protocol.id))).scalar_one()
    p.result = ParticipantResult.passed
    await db.commit()
    resp = await http.post(f"/api/v1/admin/protocols/{dup.id}/import-participants", headers=auth(token))
    assert resp.json()["added"] == 0 and resp.json()["skipped_already_certified"] == 1


async def test_org_viewer_sees_mixed_batch_with_own_worker(http, db):
    psp1 = await _psp(db, "НГДУ-1")
    psp2 = await _psp(db, "НГДУ-2")
    batch = await _batch_with_course(db)  # поток без организации — сборный
    from app.models.course import Course
    course = (await db.execute(select(Course).limit(1))).scalars().first()
    for org in (psp1, psp2):
        u = User(id=uuid4(), login=f"w{uuid4().hex[:5]}", password_hash="x", full_name="Работник",
                 normalized_full_name="работник", organization_id=org.id, is_active=True)
        db.add(u)
        await db.flush()
        db.add(UserCourseAssignment(user_id=u.id, course_id=course.id, discipline_id=course.discipline_id,
                                    batch_id=batch.id, status=AssignmentStatus.assigned))
    _, viewer = await make_admin(db, organization_id=psp1.id, is_org_viewer=True)
    await db.commit()
    resp = await http.get("/api/v1/admin/batches", headers=auth(viewer))
    assert [b["id"] for b in resp.json()] == [str(batch.id)]
    assert (await http.get(f"/api/v1/admin/batches/{batch.id}", headers=auth(viewer))).status_code == 200

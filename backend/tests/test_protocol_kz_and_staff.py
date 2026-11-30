"""Корпоративные протоколы и сотрудники учебного центра:
категория ИТР/рабочие, комиссия из прошлого протокола, роли админов."""
from datetime import date
from uuid import uuid4

from app.models.protocol import CommissionRole, Protocol, ProtocolCommissionMember
from tests.conftest import make_admin, make_training_type


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _protocol_with_commission(db, admin, tt, category, members, exam=date(2026, 9, 1)):
    p = Protocol(id=uuid4(), protocol_number=f"P-{uuid4().hex[:4]}", training_type_id=tt.id,
                 exam_date=exam, staff_category=category, created_by_id=admin.id)
    db.add(p)
    await db.flush()
    for i, (person, role) in enumerate(members):
        db.add(ProtocolCommissionMember(
            id=uuid4(), protocol_id=p.id, admin_user_id=getattr(person, "id", None),
            full_name=getattr(person, "full_name", person), role=role, sort_order=i,
            position_title="старая должность"))
    await db.flush()
    return p


async def test_staff_category_saved_and_patched(http, db):
    tt = await make_training_type(db, code=f"ptm_{uuid4().hex[:4]}")
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()

    r = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
        "protocol_number": "66", "training_type_id": str(tt.id), "exam_date": "2026-09-21",
        "staff_category": "itr"})
    assert r.status_code == 201, r.text
    assert r.json()["staff_category"] == "itr"

    r = await http.patch(f"/api/v1/admin/protocols/{r.json()['id']}", headers=auth(token),
                         json={"staff_category": "workers"})
    assert r.json()["staff_category"] == "workers"

    bad = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
        "protocol_number": "67", "training_type_id": str(tt.id), "exam_date": "2026-09-21",
        "staff_category": "boss"})
    assert bad.status_code == 422


async def test_new_protocol_takes_commission_of_previous_same_kind(http, db):
    tt = await make_training_type(db, code=f"biot_{uuid4().hex[:4]}")
    me, token = await make_admin(db, is_superadmin=True)
    chair, _ = await make_admin(db, full_name="Союнов Нурберген Джомартович", is_superadmin=True, is_commission_eligible=True)
    member, _ = await make_admin(db, full_name="Токбанова Гульнара Каиржановна", is_superadmin=True, is_commission_eligible=True)
    gone, _ = await make_admin(db, full_name="Уволен Ушёл", is_superadmin=True, is_commission_eligible=True)
    other, _ = await make_admin(db, full_name="Только Рабочие", is_superadmin=True, is_commission_eligible=True)
    chair.position_title = "Оқу орталығының бастығы"
    await _protocol_with_commission(db, me, tt, "itr", [
        (chair, CommissionRole.chair), (member, CommissionRole.member),
        (gone, CommissionRole.member), ("Кәсіподақ өкілі", CommissionRole.member)])
    await _protocol_with_commission(db, me, tt, "workers", [(other, CommissionRole.chair)], exam=date(2026, 10, 1))
    gone.is_active = False
    await db.commit()

    r = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
        "protocol_number": "36", "training_type_id": str(tt.id), "exam_date": "2026-11-01",
        "staff_category": "itr"})
    got = [(m["full_name"], m["role"], m["position_title"]) for m in r.json()["commission_members"]]
    assert got == [
        ("Союнов Нурберген Джомартович", "chair", "Оқу орталығының бастығы"),  # текущая должность
        ("Токбанова Гульнара Каиржановна", "member", None),
        ("Кәсіподақ өкілі", "member", "старая должность"),  # без аккаунта — как было
    ]


async def test_admin_with_commission_keeps_admin_rights(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    await db.commit()

    r = await http.post("/api/v1/admin/admin-users", headers=auth(token), json={
        "full_name": "Менливали Маржан Менливалиқызы", "login": "menlivali", "password": "Pass-12345",
        "is_commission_eligible": True, "is_superadmin": True})
    assert r.status_code == 201, r.text
    login = await http.post("/api/v1/auth/login", json={"login": "menlivali", "password": "Pass-12345"})
    assert login.json()["is_commission"] is False  # полный интерфейс администратора

    # Галочка «в комиссии» у обычного админа не превращает его в «только подпись».
    plain = (await http.post("/api/v1/admin/admin-users", headers=auth(token), json={
        "full_name": "Методист Обычный", "password": "Pass-12345"})).json()
    r = await http.patch(f"/api/v1/admin/admin-users/{plain['id']}", headers=auth(token),
                         json={"is_commission_eligible": True})
    assert r.json()["is_commission_eligible"] and r.json()["is_superadmin"]

    # А подписанту нельзя снять галочку — он стал бы администратором.
    signer = (await http.post("/api/v1/admin/admin-users", headers=auth(token), json={
        "full_name": "Подписант Только", "is_commission_eligible": True})).json()
    r = await http.patch(f"/api/v1/admin/admin-users/{signer['id']}", headers=auth(token),
                         json={"is_commission_eligible": False})
    assert r.status_code == 409


async def test_deactivate_admin(http, db):
    me, token = await make_admin(db, is_superadmin=True)
    await db.commit()
    other = (await http.post("/api/v1/admin/admin-users", headers=auth(token), json={
        "full_name": "Ушедший Сотрудник", "login": "leaver", "password": "Pass-12345"})).json()

    assert (await http.patch(f"/api/v1/admin/admin-users/{me.id}", headers=auth(token),
                             json={"is_active": False})).status_code == 409
    r = await http.patch(f"/api/v1/admin/admin-users/{other['id']}", headers=auth(token), json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    login = await http.post("/api/v1/auth/login", json={"login": "leaver", "password": "Pass-12345"})
    assert login.status_code == 401


async def test_public_config_has_protocol_style(http):
    data = (await http.get("/api/v1/public/config")).json()
    assert data["protocol_style"] == "ru"
    assert "org_training_center_kz" in data

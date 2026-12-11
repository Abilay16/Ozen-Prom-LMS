"""Убрать сотрудника из потока (не пришёл: больничный, отпуск)."""
from uuid import uuid4

from sqlalchemy import select

from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.protocol import ProtocolParticipant, ProtocolStatus
from app.models.user import User
from tests.conftest import make_admin, make_batch_with_users, make_protocol, make_training_type


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def test_members_list_and_remove(http, db):
    admin, token = await make_admin(db, is_superadmin=True)
    batch, users, _ = await make_batch_with_users(
        db, [AssignmentStatus.assigned, AssignmentStatus.passed, AssignmentStatus.in_progress])
    users[0].batch_id = batch.id
    protocol = await make_protocol(db, admin, await make_training_type(db), batch)
    db.add(ProtocolParticipant(protocol_id=protocol.id, user_id=users[0].id, full_name=users[0].full_name))
    await db.commit()

    r = await http.get(f"/api/v1/admin/batches/{batch.id}/members", headers=auth(token))
    assert r.status_code == 200, r.text
    by_name = {m["full_name"]: m for m in r.json()}
    assert len(by_name) == 3
    assert by_name["Сотрудник 1"]["can_remove"] is True
    assert by_name["Сотрудник 2"]["can_remove"] is False  # уже сдал
    assert by_name["Сотрудник 1"]["courses"][0]["status_label"] == "не начал"

    r = await http.delete(f"/api/v1/admin/batches/{batch.id}/users/{users[0].id}", headers=auth(token))
    assert r.status_code == 200, r.text
    assert r.json()["removed_from_protocols"] == 1

    left = (await db.execute(select(UserCourseAssignment.user_id).where(
        UserCourseAssignment.batch_id == batch.id))).scalars().all()
    assert users[0].id not in left and len(left) == 2
    user = (await db.execute(select(User).where(User.id == users[0].id))).scalar_one()
    await db.refresh(user)
    assert user.is_active and user.batch_id is None  # учётная запись осталась
    assert not (await db.execute(select(ProtocolParticipant).where(
        ProtocolParticipant.user_id == users[0].id))).first()

    # Сдавшего убрать нельзя; повторно убранного — уже нет в потоке.
    r = await http.delete(f"/api/v1/admin/batches/{batch.id}/users/{users[1].id}", headers=auth(token))
    assert r.status_code == 409
    r = await http.delete(f"/api/v1/admin/batches/{batch.id}/users/{users[0].id}", headers=auth(token))
    assert r.status_code == 404


async def test_cannot_remove_from_protocol_on_signing(http, db):
    admin, token = await make_admin(db, is_superadmin=True)
    batch, users, _ = await make_batch_with_users(db, [AssignmentStatus.failed])
    protocol = await make_protocol(db, admin, await make_training_type(db), batch)
    protocol.status = ProtocolStatus.awaiting_signatures
    db.add(ProtocolParticipant(protocol_id=protocol.id, user_id=users[0].id, full_name=users[0].full_name))
    await db.commit()

    r = await http.delete(f"/api/v1/admin/batches/{batch.id}/users/{users[0].id}", headers=auth(token))
    assert r.status_code == 409
    assert "протокол" in r.json()["detail"]


async def test_remove_needs_full_admin(http, db):
    _, token = await make_admin(db, is_commission_eligible=True)
    _, super_token = await make_admin(db, is_superadmin=True)
    batch, users, _ = await make_batch_with_users(db, [AssignmentStatus.assigned])
    await db.commit()
    r = await http.delete(f"/api/v1/admin/batches/{batch.id}/users/{users[0].id}", headers=auth(token))
    assert r.status_code == 403
    r = await http.delete(f"/api/v1/admin/batches/{uuid4()}/users/{users[0].id}",
                          headers=auth(super_token))
    assert r.status_code == 404

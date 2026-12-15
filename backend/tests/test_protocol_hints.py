"""Подсказки приказа в протоколе."""
from uuid import uuid4

from tests.conftest import make_admin, make_training_type


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def test_order_suggestions(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    tt = await make_training_type(db, code=f"tt{uuid4().hex[:6]}")
    await db.commit()
    base = {"training_type_id": str(tt.id), "exam_date": "2026-12-18"}
    for n in ("1", "2"):
        r = await http.post("/api/v1/admin/protocols", headers=auth(token), json={
            **base, "protocol_number": n, "order_number": "05/пп", "order_date": "2026-01-10"})
        assert r.status_code == 201, r.text

    orders = (await http.get("/api/v1/admin/protocols/order-suggestions", headers=auth(token),
                             params={"training_type_id": str(tt.id)})).json()
    assert orders == [{"order_number": "05/пп", "order_date": "2026-01-10"}]

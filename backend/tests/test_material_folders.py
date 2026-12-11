"""Папки материалов курса: создать, переименовать, перенести, порядок, удалить."""
from uuid import uuid4

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.assignment import UserCourseAssignment
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.material import CourseMaterial, MaterialType
from app.models.user import User
from app.core.security import hash_password
from tests.conftest import make_admin


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _course_with_materials(db, n=3):
    disc = Discipline(id=uuid4(), code=f"D{uuid4().hex[:5]}", name="ГО")
    course = Course(id=uuid4(), discipline_id=disc.id, name="ГО")
    db.add_all([disc, course])
    await db.flush()
    mats = [CourseMaterial(id=uuid4(), course_id=course.id, title=f"Слайд {i}",
                           material_type=MaterialType.external_link, url="https://example.org", sort_order=i)
            for i in range(1, n + 1)]
    db.add_all(mats)
    await db.flush()
    return course, mats


async def test_folders_crud_move_and_order(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    course, mats = await _course_with_materials(db)
    await db.commit()
    base = f"/api/v1/admin/materials/courses/{course.id}"

    r = await http.post(f"{base}/folders", headers=auth(token), json={"name": " Презентации "})
    assert r.status_code == 201, r.text
    slides = r.json()
    assert slides["name"] == "Презентации"
    docs = (await http.post(f"{base}/folders", headers=auth(token), json={"name": "Нормативка"})).json()
    assert (await http.post(f"{base}/folders", headers=auth(token), json={"name": "  "})).status_code == 422

    r = await http.patch(f"/api/v1/admin/materials/folders/{docs['id']}", headers=auth(token),
                         json={"name": "Нормативные документы"})
    assert r.json()["name"] == "Нормативные документы"

    r = await http.post(f"{base}/move", headers=auth(token),
                        json={"material_ids": [str(mats[0].id), str(mats[1].id)], "folder_id": slides["id"]})
    assert r.json() == {"moved": 2}
    r = await http.patch(f"/api/v1/admin/materials/{mats[2].id}", headers=auth(token), json={"folder_id": docs["id"]})
    assert r.status_code == 200

    await http.post(f"{base}/folders/order", headers=auth(token), json={"ids": [docs["id"], slides["id"]]})
    names = [f["name"] for f in (await http.get(f"{base}/folders", headers=auth(token))).json()]
    assert names == ["Нормативные документы", "Презентации"]

    await http.post(f"{base}/order", headers=auth(token), json={"ids": [str(mats[1].id), str(mats[0].id)]})
    listed = (await http.get(f"/api/v1/admin/courses/{course.id}/materials", headers=auth(token))).json()
    assert [m["title"] for m in listed][:2] == ["Слайд 2", "Слайд 1"]
    assert {m["title"]: m["folder_id"] for m in listed}["Слайд 3"] == docs["id"]

    # Удаление папки материалы не удаляет — они остаются без папки.
    assert (await http.delete(f"/api/v1/admin/materials/folders/{slides['id']}", headers=auth(token))).status_code == 204
    rows = (await db.execute(select(CourseMaterial).where(CourseMaterial.course_id == course.id))).scalars().all()
    for m in rows:
        await db.refresh(m)
    assert len(rows) == 3
    assert sorted(str(m.folder_id) for m in rows if m.folder_id) == [docs["id"]]


async def test_folder_of_other_course_rejected(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    course, mats = await _course_with_materials(db, 1)
    other, _ = await _course_with_materials(db, 1)
    await db.commit()
    foreign = (await http.post(f"/api/v1/admin/materials/courses/{other.id}/folders", headers=auth(token),
                               json={"name": "Чужая"})).json()
    r = await http.post(f"/api/v1/admin/materials/courses/{course.id}/move", headers=auth(token),
                        json={"material_ids": [str(mats[0].id)], "folder_id": foreign["id"]})
    assert r.status_code == 404


async def test_learner_sees_folders(http, db):
    _, token = await make_admin(db, is_superadmin=True)
    course, mats = await _course_with_materials(db, 2)
    user = User(id=uuid4(), login=f"u_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                full_name="Слушатель", normalized_full_name="слушатель")
    db.add(user)
    await db.flush()
    a = UserCourseAssignment(id=uuid4(), user_id=user.id, course_id=course.id, discipline_id=course.discipline_id)
    db.add(a)
    await db.commit()
    folder = (await http.post(f"/api/v1/admin/materials/courses/{course.id}/folders", headers=auth(token),
                              json={"name": "Презентации"})).json()
    await http.post(f"/api/v1/admin/materials/courses/{course.id}/move", headers=auth(token),
                    json={"material_ids": [str(mats[1].id)], "folder_id": folder["id"]})

    learner = create_access_token(str(user.id), {"role": "learner"})
    data = (await http.get(f"/api/v1/learner/me/courses/{a.id}", headers=auth(learner))).json()
    assert data["course"]["folders"] == [{"id": folder["id"], "name": "Презентации"}]
    by_title = {m["title"]: m["folder_id"] for m in data["course"]["materials"]}
    assert by_title == {"Слайд 1": None, "Слайд 2": folder["id"]}

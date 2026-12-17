"""Пробный тест (без записи результатов) и публичные настройки установки."""
from uuid import uuid4

from sqlalchemy import select, func

from app.core.config import settings
from app.models.assignment import UserCourseAssignment, AssignmentStatus
from app.models.attempt import TestAttempt
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.test import Test, TestQuestion, TestQuestionOption
from app.models.user import User
from app.core.security import create_access_token


async def _setup(db):
    disc = Discipline(code=f"P{uuid4().hex[:6]}", name="Пробная")
    db.add(disc)
    await db.flush()
    course = Course(discipline_id=disc.id, name="Курс для пробы")
    db.add(course)
    await db.flush()
    test = Test(course_id=course.id, pass_score=60, max_attempts=1, time_limit_minutes=0, show_correct_answers=True)
    db.add(test)
    await db.flush()
    right = {}
    for i in range(3):
        q = TestQuestion(test_id=test.id, text=f"Вопрос {i}", sort_order=i)
        db.add(q)
        await db.flush()
        ok = TestQuestionOption(question_id=q.id, text="Да", is_correct=True, sort_order=1)
        bad = TestQuestionOption(question_id=q.id, text="Нет", is_correct=False, sort_order=2)
        db.add_all([ok, bad])
        await db.flush()
        right[str(q.id)] = (str(ok.id), str(bad.id))
    user = User(id=uuid4(), login=f"p_{uuid4().hex[:6]}", password_hash="x", full_name="Пробов",
                normalized_full_name="пробов", is_active=True)
    db.add(user)
    await db.flush()
    a = UserCourseAssignment(user_id=user.id, course_id=course.id, discipline_id=disc.id,
                             status=AssignmentStatus.assigned)
    db.add(a)
    await db.commit()
    token = create_access_token(str(user.id), {"role": "learner"})
    return a, test, right, {"Authorization": f"Bearer {token}"}


async def test_public_config_has_branding(http):
    resp = await http.get("/api/v1/public/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["org_short_name"] == settings.ORG_SHORT_NAME
    assert "practice_tests_enabled" in data
    assert "SECRET" not in str(data)
    assert isinstance(data["training_types"], list)


async def test_public_config_lists_only_active_training_types(http, db):
    from app.models.training_type import TrainingType
    db.add_all([
        TrainingType(code="go", name_ru="Гражданская оборона", name_short="ГО", is_active=True),
        TrainingType(code="elektro", name_ru="Электробезопасность", name_short="ЭлБез", is_active=False),
        TrainingType(code="biot", name_ru="Безопасность и охрана труда", name_short="БиОТ", is_active=True),
    ])
    await db.commit()
    data = (await http.get("/api/v1/public/config")).json()
    assert [t["code"] for t in data["training_types"]] == ["biot", "go"]


async def test_practice_disabled_by_default(http, db, monkeypatch):
    monkeypatch.setattr(settings, "PRACTICE_TESTS_ENABLED", False)
    a, _, _, h = await _setup(db)
    resp = await http.get(f"/api/v1/learner/me/courses/{a.id}/practice", headers=h)
    assert resp.status_code == 403


async def test_practice_checks_without_writing_anything(http, db, monkeypatch):
    monkeypatch.setattr(settings, "PRACTICE_TESTS_ENABLED", True)
    a, test, right, h = await _setup(db)

    resp = await http.get(f"/api/v1/learner/me/courses/{a.id}/practice", headers=h)
    assert resp.status_code == 200, resp.text
    qs = resp.json()["questions"]
    assert len(qs) == 3
    assert all("is_correct" not in o for q in qs for o in q["options"])

    ids = list(right)
    answers = [
        {"question_id": ids[0], "option_id": right[ids[0]][0]},   # верно
        {"question_id": ids[1], "option_id": right[ids[1]][1]},   # неверно
        {"question_id": ids[2], "option_id": right[ids[0]][0]},   # чужой вариант = нет ответа
    ]
    for _ in range(3):  # больше, чем max_attempts — пробный тест попыток не тратит
        resp = await http.post(f"/api/v1/learner/me/courses/{a.id}/practice/check", json={"answers": answers}, headers=h)
        assert resp.status_code == 200, resp.text
    data = resp.json()
    assert (data["score"], data["max_score"], data["score_percent"], data["passed"]) == (1, 3, 33, False)
    review = {r["question_id"]: r for r in data["review"]}
    assert review[ids[0]]["is_correct"] and not review[ids[1]]["is_correct"]
    assert review[ids[2]]["selected_option_id"] is None
    assert review[ids[1]]["correct_option_ids"] == [right[ids[1]][0]]

    await db.refresh(a)
    assert a.status == AssignmentStatus.assigned
    n = (await db.execute(select(func.count()).select_from(TestAttempt).where(TestAttempt.assignment_id == a.id))).scalar()
    assert n == 0


async def test_practice_hides_answers_when_test_forbids(http, db, monkeypatch):
    monkeypatch.setattr(settings, "PRACTICE_TESTS_ENABLED", True)
    a, test, right, h = await _setup(db)
    test.show_correct_answers = False
    await db.commit()
    resp = await http.post(f"/api/v1/learner/me/courses/{a.id}/practice/check", json={"answers": []}, headers=h)
    assert resp.status_code == 200
    assert all(r["correct_option_ids"] == [] for r in resp.json()["review"])


async def test_practice_only_own_assignment(http, db, monkeypatch):
    monkeypatch.setattr(settings, "PRACTICE_TESTS_ENABLED", True)
    a, _, _, _ = await _setup(db)
    _, _, _, other = await _setup(db)
    resp = await http.get(f"/api/v1/learner/me/courses/{a.id}/practice", headers=other)
    assert resp.status_code == 404

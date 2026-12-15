"""Экзамен: случайные N вопросов, продолжение попытки, автосохранение, пересдача."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.attempt import AttemptStatus, TestAttempt
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.test import Test, TestQuestion, TestQuestionOption
from app.models.user import User
from tests.conftest import make_admin


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _setup(db, bank=10, exam=4, pass_score=75, max_attempts=1, minutes=0):
    disc = Discipline(id=uuid4(), code=f"D{uuid4().hex[:5]}", name="БиОТ")
    course = Course(id=uuid4(), discipline_id=disc.id, name="БиОТ ИТР")
    test = Test(id=uuid4(), course_id=course.id, pass_score=pass_score, max_attempts=max_attempts,
                time_limit_minutes=minutes, exam_question_count=exam)
    db.add_all([disc, course, test])
    await db.flush()
    correct = {}
    for i in range(bank):
        q = TestQuestion(id=uuid4(), test_id=test.id, text=f"Вопрос {i}", sort_order=i)
        db.add(q)
        await db.flush()
        ok = TestQuestionOption(id=uuid4(), question_id=q.id, text="верно", is_correct=True, sort_order=0)
        bad = TestQuestionOption(id=uuid4(), question_id=q.id, text="неверно", is_correct=False, sort_order=1)
        db.add_all([ok, bad])
        correct[str(q.id)] = (str(ok.id), str(bad.id))
    user = User(id=uuid4(), login=f"l_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                full_name="Слушатель", normalized_full_name="слушатель", is_active=True)
    db.add(user)
    await db.flush()
    a = UserCourseAssignment(id=uuid4(), user_id=user.id, course_id=course.id,
                             discipline_id=disc.id, status=AssignmentStatus.assigned)
    db.add(a)
    await db.commit()
    return a, correct, create_access_token(str(user.id), {"role": "learner"})


def _answers(questions, correct, n_right):
    return [{"question_id": q["id"], "option_id": correct[q["id"]][0 if i < n_right else 1]}
            for i, q in enumerate(questions)]


async def test_sample_resume_and_exact_pass(http, db):
    a, correct, token = await _setup(db)
    url = f"/api/v1/learner/me/courses/{a.id}/start-test"
    first = (await http.post(url, headers=auth(token))).json()
    assert first["total_questions"] == 4 and len({q["id"] for q in first["questions"]}) == 4

    # Сохранили ответ и «закрыли вкладку» — та же попытка, те же вопросы, ответ на месте.
    qid = first["questions"][0]["id"]
    r = await http.put(f"/api/v1/learner/me/tests/{first['attempt_id']}/draft", headers=auth(token),
                       json={"answers": {qid: correct[qid][0], "чужой": "x"}})
    assert r.status_code == 200 and r.json()["saved"] == 1
    again = (await http.post(url, headers=auth(token))).json()
    assert again["attempt_id"] == first["attempt_id"]
    assert [q["id"] for q in again["questions"]] == [q["id"] for q in first["questions"]]
    assert again["draft_answers"] == {qid: correct[qid][0]}

    # 3 из 4 = 75% — ровно порог, зачёт; считается только по выпавшим вопросам.
    res = (await http.post(f"/api/v1/learner/me/tests/{first['attempt_id']}/submit", headers=auth(token),
                           json={"answers": _answers(first["questions"], correct, 3)})).json()
    assert res["max_score"] == 4 and res["score"] == 3 and res["passed"] is True


async def test_one_attempt_then_retake_keeps_history(http, db):
    a, correct, token = await _setup(db)
    _, admin_token = await make_admin(db, is_superadmin=True)
    await db.commit()
    url = f"/api/v1/learner/me/courses/{a.id}/start-test"
    st = (await http.post(url, headers=auth(token))).json()
    res = (await http.post(f"/api/v1/learner/me/tests/{st['attempt_id']}/submit", headers=auth(token),
                           json={"answers": _answers(st["questions"], correct, 2)})).json()
    assert res["passed"] is False
    assert (await http.post(url, headers=auth(token))).status_code == 403

    r = await http.post(f"/api/v1/admin/progress/{a.id}/allow-retake", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    st2 = await http.post(url, headers=auth(token))
    assert st2.status_code == 200, st2.text
    aid = a.id
    db.expire_all()
    attempts = (await db.execute(select(TestAttempt).where(TestAttempt.assignment_id == aid))).scalars().all()
    assert len(attempts) == 2  # первая попытка осталась в истории


async def test_expired_attempt_counts_saved_answers(http, db):
    a, correct, token = await _setup(db, max_attempts=1, minutes=10)
    url = f"/api/v1/learner/me/courses/{a.id}/start-test"
    st = (await http.post(url, headers=auth(token))).json()
    assert st["ends_at"]
    draft = {q["id"]: correct[q["id"]][0] for q in st["questions"]}
    await http.put(f"/api/v1/learner/me/tests/{st['attempt_id']}/draft", headers=auth(token), json={"answers": draft})

    # Телефон сел, вернулся через час: время вышло — засчитано сохранённое.
    attempt = await db.get(TestAttempt, st["attempt_id"])
    attempt.started_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.commit()
    r = await http.post(url, headers=auth(token))
    assert r.status_code == 403 and "сдан" in r.text
    db.expire_all()
    attempt = await db.get(TestAttempt, st["attempt_id"])
    assert attempt.status == AttemptStatus.completed and attempt.passed is True

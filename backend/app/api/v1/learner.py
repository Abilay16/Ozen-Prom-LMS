from uuid import UUID
from typing import List, Optional
from pydantic import BaseModel

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentLearner, DB
from app.models.assignment import UserCourseAssignment, AssignmentStatus
from app.models.attempt import TestAttempt, AttemptStatus
from app.models.course import Course
from app.models.material import CourseMaterial
from app.models.test import Test, TestQuestion
from app.core.exceptions import NotFoundError, ForbiddenError, ValidationError

router = APIRouter()


async def _assert_material_assigned(db, user_id: UUID, course_id: UUID) -> None:
    """Ensure the learner has an assignment for the material's course —
    prevents any authenticated learner from accessing another course's
    materials by guessing/sharing a material_id."""
    result = await db.execute(
        select(UserCourseAssignment.id).where(
            UserCourseAssignment.user_id == user_id,
            UserCourseAssignment.course_id == course_id,
        )
    )
    if result.scalar_one_or_none() is None:
        raise ForbiddenError("Материал не назначен вам")


@router.get("/me")
async def get_me(learner: CurrentLearner, db: DB):
    # Load org and position for the print card
    from sqlalchemy import select as _select
    from app.models.user import User
    user_q = await db.execute(
        _select(User)
        .options(selectinload(User.organization), selectinload(User.position))
        .where(User.id == learner.id)
    )
    user = user_q.scalar_one_or_none() or learner
    return {
        "id": str(learner.id),
        "login": learner.login,
        "full_name": learner.full_name,
        "verify_token": str(learner.verify_token) if learner.verify_token else None,
        "organization_name": user.organization.name if user.organization else None,
        "position": user.position_raw or (user.position.name if user.position else None),
        # Фото для карты работника (сам файл отдаётся публично по id).
        "photo_url": f"/api/v1/users/{learner.id}/photo" if user.photo_path else None,
    }


@router.get("/me/courses")
async def my_courses(db: DB, learner: CurrentLearner):
    result = await db.execute(
        select(UserCourseAssignment)
        .options(
            selectinload(UserCourseAssignment.course),
            selectinload(UserCourseAssignment.discipline),
            selectinload(UserCourseAssignment.batch),
            selectinload(UserCourseAssignment.attempts),
        )
        .where(UserCourseAssignment.user_id == learner.id)
        .order_by(UserCourseAssignment.assigned_at.desc())
    )
    return result.scalars().all()


@router.get("/me/courses/{assignment_id}")
async def get_course_detail(assignment_id: UUID, db: DB, learner: CurrentLearner):
    from fastapi.encoders import jsonable_encoder
    from app.api.v1.tests import course_tests
    result = await db.execute(
        select(UserCourseAssignment)
        .options(
            selectinload(UserCourseAssignment.course).selectinload(Course.materials),
            selectinload(UserCourseAssignment.course).selectinload(Course.folders),
            selectinload(UserCourseAssignment.discipline),
            selectinload(UserCourseAssignment.batch),
            selectinload(UserCourseAssignment.attempts),
        )
        .where(
            UserCourseAssignment.id == assignment_id,
            UserCourseAssignment.user_id == learner.id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise NotFoundError("Назначение не найдено")
    data = jsonable_encoder(assignment)
    # Тесты на выбор (варианты и языки) — только те, где есть вопросы.
    tests = [t for t in await course_tests(db, assignment.course_id) if t["question_count"]]
    titles = {t["id"]: t for t in tests}
    for a in data.get("attempts") or []:
        t = titles.get(str(a.get("test_id")))
        a["test_title"] = t["title"] if t else None
        a["test_language"] = t["language"] if t else None
    data["tests"] = tests
    # Папки материалов — в порядке, заданном в админке (материалы ссылаются по folder_id).
    data["course"]["folders"] = [{"id": str(f.id), "name": f.name} for f in assignment.course.folders]
    return data


async def _pick_test(db, assignment: UserCourseAssignment, test_id: UUID | None) -> Test:
    """Тест курса, который выбрал слушатель (вариант и язык).
    Если у курса один тест с вопросами — выбирать нечего."""
    from sqlalchemy import func
    with_questions = (await db.execute(
        select(Test).join(TestQuestion, TestQuestion.test_id == Test.id)
        .where(Test.course_id == assignment.course_id)
        .group_by(Test.id).having(func.count(TestQuestion.id) > 0)
    )).scalars().all()
    if not with_questions:
        raise NotFoundError("Для этого курса нет теста")
    if test_id is None:
        if len(with_questions) > 1:
            raise ValidationError("Выберите тест и язык")
        return with_questions[0]
    for t in with_questions:
        if t.id == test_id:
            return t
    raise NotFoundError("Тест не найден в этом курсе")


class StartTest(BaseModel):
    test_id: Optional[UUID] = None


def _attempt_deadline(attempt: TestAttempt, test: Test):
    from datetime import timedelta
    if not (test.time_limit_minutes and attempt.started_at):
        return None
    return attempt.started_at + timedelta(minutes=test.time_limit_minutes)


async def _load_test_full(db, test_id) -> Test:
    return (await db.execute(
        select(Test)
        .options(selectinload(Test.questions).selectinload(TestQuestion.options))
        .where(Test.id == test_id)
    )).scalar_one()


def _attempt_payload(attempt: TestAttempt, test: Test) -> dict:
    """Вопросы попытки без правильных ответов. Варианты ответа перемешаны,
    но одинаково при каждом открытии этой попытки."""
    import random
    from app.api.v1.tests import question_out
    by_id = {str(q.id): q for q in test.questions}
    ids = attempt.question_ids or list(by_id)
    questions = []
    for qid in ids:
        q = by_id.get(qid)
        if not q:
            continue
        out = question_out(q, with_answers=False)
        random.Random(f"{attempt.id}:{qid}").shuffle(out["options"])
        questions.append(out)
    deadline = _attempt_deadline(attempt, test)
    return {
        "attempt_id": str(attempt.id),
        "test_id": str(test.id),
        "test_title": test.title,
        "test_language": test.language,
        "time_limit_minutes": test.time_limit_minutes,
        "ends_at": deadline.isoformat() if deadline else None,
        "pass_score": test.pass_score,
        "total_questions": len(questions),
        "questions": questions,
        "draft_answers": attempt.draft_answers or {},
    }


def _attempt_limit(test: Test, assignment: UserCourseAssignment) -> int:
    """0 — без ограничения; иначе лимит теста плюс выданные на пересдачу."""
    return test.max_attempts + (assignment.extra_attempts or 0) if test.max_attempts > 0 else 0


@router.post("/me/courses/{assignment_id}/start-test")
async def start_test(assignment_id: UUID, db: DB, learner: CurrentLearner, body: Optional[StartTest] = None):
    import random
    from datetime import datetime, timezone
    from app.services.tests.engine import TestEngineService

    result = await db.execute(
        select(UserCourseAssignment).where(
            UserCourseAssignment.id == assignment_id,
            UserCourseAssignment.user_id == learner.id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise NotFoundError("Назначение не найдено")
    if assignment.status == AssignmentStatus.passed:
        raise ForbiddenError("Курс уже пройден")

    # Попытки считаются на курс, а не на вариант: смена языка или варианта
    # не даёт новых попыток.
    attempts = (await db.execute(
        select(TestAttempt).where(
            TestAttempt.assignment_id == assignment_id,
            TestAttempt.user_id == learner.id,
        )
    )).scalars().all()

    # Незавершённая попытка (закрыли вкладку, сел телефон) — продолжаем её:
    # те же вопросы, тот же таймер, сохранённые ответы. Если время вышло —
    # засчитываем то, что успели сохранить.
    open_attempt = next((a for a in attempts if a.status == AttemptStatus.in_progress), None)
    if open_attempt:
        open_test = await _load_test_full(db, open_attempt.test_id)
        deadline = _attempt_deadline(open_attempt, open_test)
        if deadline is None or datetime.now(timezone.utc) < deadline:
            return _attempt_payload(open_attempt, open_test)
        draft = [{"question_id": q, "option_id": o} for q, o in (open_attempt.draft_answers or {}).items()]
        await TestEngineService(db).calculate_result(open_attempt, draft, saved_in_time=True)
        # Фиксируем сразу: ниже возможна ошибка «попытки исчерпаны», и откат
        # вернул бы попытку в «в процессе».
        await db.commit()
        await db.refresh(assignment)
        if assignment.status == AssignmentStatus.passed:
            raise ForbiddenError("Время прошлой попытки вышло — по сохранённым ответам тест сдан")

    test = await _pick_test(db, assignment, body.test_id if body else None)
    limit = _attempt_limit(test, assignment)
    if limit and len(attempts) >= limit:
        raise ForbiddenError("Попытки исчерпаны. Для пересдачи обратитесь к администратору.")

    loaded_test = await _load_test_full(db, test.id)
    ids = [str(q.id) for q in loaded_test.questions]
    if loaded_test.exam_question_count and loaded_test.exam_question_count < len(ids):
        ids = random.sample(ids, loaded_test.exam_question_count)
    else:
        random.shuffle(ids)

    attempt = TestAttempt(
        user_id=learner.id,
        assignment_id=assignment_id,
        test_id=test.id,
        attempt_number=len(attempts) + 1,
        question_ids=ids,
    )
    db.add(attempt)
    assignment.status = AssignmentStatus.in_progress
    await db.flush()
    return _attempt_payload(attempt, loaded_test)


class DraftAnswers(BaseModel):
    answers: dict[str, Optional[str]]  # {question_id: option_id}


@router.put("/me/tests/{attempt_id}/draft")
async def save_draft(attempt_id: UUID, body: DraftAnswers, db: DB, learner: CurrentLearner):
    """Автосохранение ответов во время экзамена."""
    from datetime import datetime, timezone
    attempt = (await db.execute(
        select(TestAttempt).where(TestAttempt.id == attempt_id, TestAttempt.user_id == learner.id)
    )).scalar_one_or_none()
    if not attempt:
        raise NotFoundError("Попытка не найдена")
    if attempt.status != AttemptStatus.in_progress:
        raise ForbiddenError("Тест уже отправлен")
    test = (await db.execute(select(Test).where(Test.id == attempt.test_id))).scalar_one()
    deadline = _attempt_deadline(attempt, test)
    if deadline and datetime.now(timezone.utc) > deadline:
        raise ForbiddenError("Время теста вышло")
    allowed = set(attempt.question_ids or [])
    attempt.draft_answers = {
        q: o for q, o in body.answers.items() if o and (not allowed or q in allowed)
    }
    await db.flush()
    return {"saved": len(attempt.draft_answers)}


class SubmitAnswers(BaseModel):
    answers: List[dict]  # [{"question_id": "...", "option_id": "..."}]


# ─── Пробный тест ────────────────────────────────────────────────────────
# Те же вопросы, что в настоящем тесте курса, но ничего не пишется в базу:
# попытки не тратятся, статус курса и протоколы не меняются. Включается
# настройкой PRACTICE_TESTS_ENABLED (корпоративная установка).

async def _practice_test(db, assignment_id: UUID, learner_id: UUID, test_id: UUID | None = None) -> Test:
    from app.core.config import settings
    if not settings.PRACTICE_TESTS_ENABLED:
        raise ForbiddenError("Пробный тест не включён")
    assignment = (await db.execute(
        select(UserCourseAssignment)
        .where(UserCourseAssignment.id == assignment_id, UserCourseAssignment.user_id == learner_id)
    )).scalar_one_or_none()
    if not assignment:
        raise NotFoundError("Назначение не найдено")
    test = await _pick_test(db, assignment, test_id)
    return (await db.execute(
        select(Test)
        .options(selectinload(Test.questions).selectinload(TestQuestion.options))
        .where(Test.id == test.id)
    )).scalar_one()


@router.get("/me/courses/{assignment_id}/practice")
async def practice_questions(assignment_id: UUID, db: DB, learner: CurrentLearner, test_id: Optional[UUID] = None):
    import random
    test = await _practice_test(db, assignment_id, learner.id, test_id)
    questions = list(test.questions)
    random.shuffle(questions)
    return {
        "time_limit_minutes": test.time_limit_minutes,
        "pass_score": test.pass_score,
        "questions": [
            {
                "id": str(q.id),
                "text": q.text,
                "image_url": f"/api/v1/question-images/{q.id}" if q.image_path else None,
                "options": [{"id": str(o.id), "text": o.text} for o in random.sample(list(q.options), len(q.options))],
            }
            for q in questions
        ],
    }


@router.post("/me/courses/{assignment_id}/practice/check")
async def practice_check(assignment_id: UUID, body: SubmitAnswers, db: DB, learner: CurrentLearner, test_id: Optional[UUID] = None):
    test = await _practice_test(db, assignment_id, learner.id, test_id)
    chosen: dict[str, str] = {}
    for a in body.answers:
        qid, oid = str(a.get("question_id") or ""), a.get("option_id")
        if qid and qid not in chosen:
            chosen[qid] = str(oid) if oid else None

    review, correct = [], 0
    for q in test.questions:
        right = [str(o.id) for o in q.options if o.is_correct]
        sel = chosen.get(str(q.id))
        valid = sel in {str(o.id) for o in q.options}
        ok = bool(valid and sel in right)
        correct += ok
        review.append({
            "question_id": str(q.id),
            "selected_option_id": sel if valid else None,
            "is_correct": ok,
            # Правильные ответы — только если админ разрешил их показывать.
            "correct_option_ids": right if test.show_correct_answers else [],
        })
    total = len(test.questions)
    percent = round(correct / total * 100) if total else 0
    return {
        "score": correct,
        "max_score": total,
        "score_percent": percent,
        "pass_score": test.pass_score,
        "passed": percent >= test.pass_score,
        "show_correct_answers": bool(test.show_correct_answers),
        "review": review,
    }


@router.post("/me/tests/{attempt_id}/submit")
async def submit_test(attempt_id: UUID, body: SubmitAnswers, db: DB, learner: CurrentLearner):
    from app.services.tests.engine import TestEngineService

    result = await db.execute(
        select(TestAttempt)
        .options(selectinload(TestAttempt.assignment))
        .where(TestAttempt.id == attempt_id, TestAttempt.user_id == learner.id)
    )
    attempt = result.scalar_one_or_none()
    if not attempt:
        raise NotFoundError("Попытка не найдена")
    if attempt.status != AttemptStatus.in_progress:
        raise ForbiddenError("Тест уже отправлен")

    engine = TestEngineService(db)
    result_data = await engine.calculate_result(attempt, body.answers)
    return result_data


@router.get("/me/tests/{attempt_id}/result")
async def get_result(attempt_id: UUID, db: DB, learner: CurrentLearner):
    result = await db.execute(
        select(TestAttempt)
        .options(selectinload(TestAttempt.test))
        .where(TestAttempt.id == attempt_id, TestAttempt.user_id == learner.id)
    )
    attempt = result.scalar_one_or_none()
    if not attempt:
        raise NotFoundError("Попытка не найдена")
    return {
        "attempt_id": str(attempt.id),
        "score": attempt.score,
        "max_score": attempt.max_score,
        "score_percent": attempt.score_percent,
        "passed": attempt.passed,
        "pass_score": attempt.test.pass_score if attempt.test else None,
        "assignment_id": str(attempt.assignment_id) if attempt.assignment_id else None,
        "finished_at": attempt.finished_at,
    }


@router.api_route("/materials/{material_id}/view", methods=["GET", "HEAD"])
async def view_material(request: Request, material_id: UUID, db: DB, token: Optional[str] = None):
    """Inline view (GET) or existence check (HEAD) for a material.
    Accepts token via Authorization: Bearer header (preferred) or ?token= query param.
    For office files (ppt/pptx/doc/docx) serves the converted PDF sidecar.
    Returns 422 when PDF sidecar is not ready yet."""
    import os
    from fastapi import HTTPException
    from fastapi.responses import Response
    from app.core.security import decode_token
    from app.core.exceptions import UnauthorizedError

    # Accept token from Authorization header (preferred) or query param
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]

    payload = decode_token(token) if token else None
    if not payload or payload.get("type") != "access" or payload.get("role") != "learner":
        raise UnauthorizedError()

    result = await db.execute(select(CourseMaterial).where(CourseMaterial.id == material_id))
    material = result.scalar_one_or_none()
    if not material or not material.file_path:
        raise NotFoundError("Материал не найден")
    await _assert_material_assigned(db, UUID(payload["sub"]), material.course_id)
    if not os.path.exists(material.file_path):
        raise NotFoundError("Файл не найден на сервере")

    ext = os.path.splitext(material.file_path)[1].lower()
    serve_path = material.file_path

    # For office files look for the converted PDF sidecar
    if ext in {'.ppt', '.pptx', '.doc', '.docx'}:
        pdf_sidecar = os.path.splitext(material.file_path)[0] + '.pdf'
        if os.path.exists(pdf_sidecar):
            serve_path = pdf_sidecar
        else:
            raise HTTPException(status_code=422, detail="not_viewable")

    # Verify resulting file is browser-viewable inline
    serve_ext = os.path.splitext(serve_path)[1].lower()
    if serve_ext not in {'.pdf', '.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg',
                         '.mp4', '.webm', '.ogv', '.mov'}:
        raise HTTPException(status_code=422, detail="not_viewable")

    # HEAD: just confirm availability without sending the body
    if request.method == "HEAD":
        return Response(status_code=200)

    return FileResponse(
        serve_path,
        filename=os.path.basename(serve_path),
        content_disposition_type="inline",
    )


@router.get("/materials/{material_id}/download")
async def download_material(material_id: UUID, db: DB, learner: CurrentLearner):
    """Secure download — only for authenticated learners."""
    import os
    result = await db.execute(select(CourseMaterial).where(CourseMaterial.id == material_id))
    material = result.scalar_one_or_none()
    if not material or not material.file_path:
        raise NotFoundError("Материал не найден")
    await _assert_material_assigned(db, learner.id, material.course_id)
    if not os.path.exists(material.file_path):
        raise NotFoundError("Файл не найден на сервере")
    return FileResponse(
        material.file_path,
        filename=os.path.basename(material.file_path),
        content_disposition_type="attachment",
    )


@router.get("/materials/{material_id}/stream")
async def stream_material(material_id: UUID, token: str, db: DB):
    """Video streaming via X-Accel-Redirect — nginx serves the file directly, Python only checks auth."""
    import os, mimetypes
    from urllib.parse import quote
    from fastapi.responses import Response
    from app.core.security import decode_token
    from app.core.exceptions import UnauthorizedError
    from app.core.config import settings

    payload = decode_token(token)
    if not payload or payload.get("type") != "access" or payload.get("role") != "learner":
        raise UnauthorizedError()

    result = await db.execute(select(CourseMaterial).where(CourseMaterial.id == material_id))
    material = result.scalar_one_or_none()
    if not material or not material.file_path:
        raise NotFoundError("Материал не найден")
    await _assert_material_assigned(db, UUID(payload["sub"]), material.course_id)
    if not os.path.exists(material.file_path):
        raise NotFoundError("Файл не найден на сервере")

    filename = os.path.basename(material.file_path)
    media_type, _ = mimetypes.guess_type(filename)

    # Build X-Accel-Redirect path with URL-encoding for Cyrillic/special chars
    relative_path = material.file_path[len(settings.STORAGE_LOCAL_PATH):]
    # URL-encode each path segment to handle Cyrillic filenames
    encoded_path = "/".join(quote(seg, safe="") for seg in relative_path.replace("\\", "/").split("/"))
    x_accel_path = "/internal/storage" + encoded_path

    return Response(
        status_code=200,
        headers={
            "X-Accel-Redirect": x_accel_path,
            "Content-Type": media_type or "video/mp4",
            "Content-Disposition": f'inline; filename="{filename}"',
        },
    )

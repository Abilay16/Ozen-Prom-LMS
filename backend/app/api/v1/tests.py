import os
from uuid import UUID
from typing import List, Literal, Optional

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import delete as sql_delete, func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentSuperAdmin as CurrentAdmin, DB
from app.core.exceptions import ConflictError, NotFoundError, ValidationError as BadRequestError
from app.models.attempt import TestAttempt
from app.models.test import LANGUAGES, Test, TestQuestion, TestQuestionOption

router = APIRouter()
public_router = APIRouter()

Language = Literal["kk", "ru"]


# ─── Ответы ───────────────────────────────────────────────────────────────────

def question_out(q: TestQuestion, with_answers: bool = True) -> dict:
    return {
        "id": str(q.id),
        "text": q.text,
        "sort_order": q.sort_order,
        "image_url": f"/api/v1/question-images/{q.id}" if q.image_path else None,
        "options": [
            {"id": str(o.id), "text": o.text, "sort_order": o.sort_order,
             **({"is_correct": o.is_correct} if with_answers else {})}
            for o in q.options
        ],
    }


def test_out(t: Test, questions: bool = False, question_count: int | None = None) -> dict:
    out = {
        "id": str(t.id),
        "course_id": str(t.course_id),
        "title": t.title,
        "language": t.language,
        "language_name": LANGUAGES.get(t.language or ""),
        "sort_order": t.sort_order,
        "pass_score": t.pass_score,
        "max_attempts": t.max_attempts,
        "time_limit_minutes": t.time_limit_minutes,
        "exam_question_count": t.exam_question_count,
        "show_correct_answers": t.show_correct_answers,
    }
    if questions:
        out["questions"] = [question_out(q) for q in t.questions]
        out["question_count"] = len(t.questions)
    elif question_count is not None:
        out["question_count"] = question_count
    return out


async def load_test(db, test_id: UUID) -> Test:
    test = (await db.execute(
        select(Test)
        .options(selectinload(Test.questions).selectinload(TestQuestion.options))
        .where(Test.id == test_id)
    )).scalar_one_or_none()
    if not test:
        raise NotFoundError("Тест не найден")
    return test


async def course_tests(db, course_id: UUID) -> list[dict]:
    """Тесты курса с числом вопросов — без самих вопросов."""
    counts = dict((await db.execute(
        select(TestQuestion.test_id, func.count())
        .join(Test, Test.id == TestQuestion.test_id)
        .where(Test.course_id == course_id)
        .group_by(TestQuestion.test_id)
    )).all())
    tests = (await db.execute(
        select(Test).where(Test.course_id == course_id)
        .order_by(Test.sort_order, Test.title, Test.language)
    )).scalars().all()
    return [test_out(t, question_count=counts.get(t.id, 0)) for t in tests]


# ─── Тесты ────────────────────────────────────────────────────────────────────

class TestCreate(BaseModel):
    title: Optional[str] = None
    language: Optional[Language] = None
    pass_score: int = 70
    max_attempts: int = 3
    time_limit_minutes: int = 0
    exam_question_count: int = 0
    show_correct_answers: bool = False


class TestUpdate(BaseModel):
    title: Optional[str] = None
    language: Optional[Language] = None
    sort_order: Optional[int] = None
    pass_score: Optional[int] = None
    max_attempts: Optional[int] = None
    time_limit_minutes: Optional[int] = None
    exam_question_count: Optional[int] = None
    show_correct_answers: Optional[bool] = None


@router.post("/courses/{course_id}", status_code=201)
async def create_test(course_id: UUID, body: TestCreate, db: DB, admin: CurrentAdmin):
    data = body.model_dump()
    data["title"] = (data["title"] or "").strip() or None
    count = (await db.execute(select(func.count()).where(Test.course_id == course_id))).scalar()
    test = Test(course_id=course_id, sort_order=count, **data)
    db.add(test)
    await db.flush()
    return test_out(await load_test(db, test.id), questions=True)


@router.get("/{test_id}")
async def get_test(test_id: UUID, db: DB, admin: CurrentAdmin):
    return test_out(await load_test(db, test_id), questions=True)


@router.patch("/{test_id}")
async def update_test(test_id: UUID, body: TestUpdate, db: DB, admin: CurrentAdmin):
    test = (await db.execute(select(Test).where(Test.id == test_id))).scalar_one_or_none()
    if not test:
        raise NotFoundError("Тест не найден")
    data = body.model_dump(exclude_unset=True)
    if "title" in data:
        data["title"] = (data["title"] or "").strip() or None
    if "pass_score" in data and not 1 <= (data["pass_score"] or 0) <= 100:
        raise BadRequestError("Проходной балл — от 1 до 100%")
    for k in ("exam_question_count", "time_limit_minutes", "max_attempts"):
        if (data.get(k) or 0) < 0:
            raise BadRequestError("Значение не может быть отрицательным")
    for k, v in data.items():
        setattr(test, k, v)
    await db.flush()
    return test_out(test)


@router.delete("/{test_id}", status_code=204)
async def delete_test(test_id: UUID, db: DB, admin: CurrentAdmin):
    test = (await db.execute(select(Test).where(Test.id == test_id))).scalar_one_or_none()
    if not test:
        raise NotFoundError("Тест не найден")
    used = (await db.execute(select(func.count()).where(TestAttempt.test_id == test_id))).scalar()
    if used:
        raise ConflictError(
            f"Тест уже сдавали ({used} попыт.) — удалить нельзя, иначе пропадут результаты. "
            "Загрузите в него новые вопросы."
        )
    from app.services.tests.importer import _image_dir
    import shutil
    await db.delete(test)
    await db.flush()
    shutil.rmtree(_image_dir(test_id), ignore_errors=True)


@router.post("/{test_id}/import", status_code=201)
async def import_into_test(test_id: UUID, db: DB, admin: CurrentAdmin, file: UploadFile = File(...)):
    """Заменить вопросы теста вопросами из файла (.docx/.doc/.rtf)."""
    from app.services.tests.importer import ImportError_, import_file, parse_test_file
    test = (await db.execute(select(Test).where(Test.id == test_id))).scalar_one_or_none()
    if not test:
        raise NotFoundError("Тест не найден")
    data = await file.read()
    try:
        questions = await run_in_threadpool(parse_test_file, file.filename or "", data)
        result = await import_file(db, test.course_id, questions, test=test)
    except ImportError_ as e:
        raise BadRequestError(str(e))
    return result


# ─── Вопросы ──────────────────────────────────────────────────────────────────

class OptionIn(BaseModel):
    text: str
    is_correct: bool
    sort_order: int = 0


class QuestionIn(BaseModel):
    text: str
    sort_order: int = 0
    options: List[OptionIn]


@router.post("/{test_id}/questions", status_code=201)
async def add_question(test_id: UUID, body: QuestionIn, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(Test).where(Test.id == test_id))
    if not result.scalar_one_or_none():
        raise NotFoundError("Тест не найден")
    last = (await db.execute(
        select(func.max(TestQuestion.sort_order)).where(TestQuestion.test_id == test_id)
    )).scalar() or 0
    question = TestQuestion(test_id=test_id, text=body.text, sort_order=body.sort_order or last + 1)
    db.add(question)
    await db.flush()
    for opt in body.options:
        db.add(TestQuestionOption(question_id=question.id, **opt.model_dump()))
    await db.flush()
    return {"id": str(question.id)}


@router.put("/questions/{question_id}")
async def replace_question(question_id: UUID, body: QuestionIn, db: DB, admin: CurrentAdmin):
    """Заменить текст вопроса и все варианты (окно редактирования)."""
    q = (await db.execute(select(TestQuestion).where(TestQuestion.id == question_id))).scalar_one_or_none()
    if not q:
        raise NotFoundError("Вопрос не найден")
    q.text = body.text
    if body.sort_order:
        q.sort_order = body.sort_order
    await db.execute(sql_delete(TestQuestionOption).where(TestQuestionOption.question_id == question_id))
    for opt in body.options:
        db.add(TestQuestionOption(question_id=question_id, **opt.model_dump()))
    await db.flush()
    return {"id": str(question_id)}


@router.delete("/questions/{question_id}", status_code=204)
async def delete_question(question_id: UUID, db: DB, admin: CurrentAdmin):
    q = (await db.execute(select(TestQuestion).where(TestQuestion.id == question_id))).scalar_one_or_none()
    if not q:
        raise NotFoundError("Вопрос не найден")
    image = q.image_path
    await db.delete(q)
    await db.flush()
    if image and os.path.isfile(image):
        os.remove(image)


# ─── Картинка вопроса (знак, схема) ───────────────────────────────────────────
# Без авторизации: <img> не шлёт токен, а картинка — знак из учебника,
# id вопроса — случайный UUID.

@public_router.get("/question-images/{question_id}")
async def question_image(question_id: UUID, db: DB):
    path = (await db.execute(
        select(TestQuestion.image_path).where(TestQuestion.id == question_id)
    )).scalar_one_or_none()
    if not path or not os.path.isfile(path):
        raise NotFoundError("Картинка не найдена")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})

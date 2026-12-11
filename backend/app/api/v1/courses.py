from uuid import UUID
from typing import Literal, Optional
from pydantic import BaseModel
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentSuperAdmin as CurrentAdmin, DB
from app.models.course import Course
from app.core.exceptions import NotFoundError

router = APIRouter()


class CourseCreate(BaseModel):
    discipline_id: UUID
    name: str
    description: Optional[str] = None
    target_positions: Optional[str] = None
    duration_hours: Optional[int] = None
    staff_category: Optional[Literal["itr", "workers"]] = None


@router.get("")
async def list_courses(
    db: DB, admin: CurrentAdmin,
    discipline_id: Optional[UUID] = None,
    archived: Optional[bool] = None,
):
    """archived=false — действующие (курс и его дисциплина активны),
    archived=true — архив (отключён курс или его дисциплина), без параметра — все."""
    from sqlalchemy import and_, not_
    from app.models.discipline import Discipline

    q = select(Course).join(Course.discipline).options(selectinload(Course.discipline))
    if discipline_id:
        q = q.where(Course.discipline_id == discipline_id)
    if archived is not None:
        live = and_(Course.is_active == True, Discipline.is_active == True)  # noqa: E712
        q = q.where(not_(live) if archived else live)
    q = q.order_by(Course.name)
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/{course_id}")
async def get_course(course_id: UUID, db: DB, admin: CurrentAdmin):
    course = (await db.execute(
        select(Course).options(selectinload(Course.discipline)).where(Course.id == course_id)
    )).scalar_one_or_none()
    if not course:
        raise NotFoundError("Курс не найден")
    return course


@router.post("", status_code=201)
async def create_course(body: CourseCreate, db: DB, admin: CurrentAdmin):
    course = Course(**body.model_dump())
    db.add(course)
    await db.flush()
    return course


@router.patch("/{course_id}")
async def update_course(course_id: UUID, data: dict, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(Course).where(Course.id == course_id))
    course = result.scalar_one_or_none()
    if not course:
        raise NotFoundError("Курс не найден")
    allowed = {"name", "description", "target_positions", "duration_hours", "is_active", "staff_category"}
    if data.get("staff_category") not in (None, "itr", "workers"):
        raise HTTPException(status_code=422, detail="Категория — itr, workers или пусто")
    for k, v in data.items():
        if k in allowed:
            setattr(course, k, v)
    return course


@router.delete("/{course_id}", status_code=204)
async def delete_course(course_id: UUID, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(Course).where(Course.id == course_id))
    course = result.scalar_one_or_none()
    if not course:
        raise NotFoundError("Курс не найден")
    from sqlalchemy import func
    from app.core.exceptions import ConflictError
    from app.models.assignment import UserCourseAssignment
    from app.models.material import CourseMaterial
    from app.api.v1.materials import _remove_material_files

    # Назначения ссылаются на курс без каскада — раньше удаление падало 500.
    # Историю обучения сотрудников не удаляем: предлагаем отключить курс.
    assigned = (await db.execute(
        select(func.count()).select_from(UserCourseAssignment).where(UserCourseAssignment.course_id == course_id)
    )).scalar_one()
    if assigned:
        raise ConflictError(
            f"Курс назначен сотрудникам ({assigned}) — удалить его нельзя, это сотрёт историю обучения. "
            "Уберите его в архив — тогда он больше не будет назначаться."
        )
    file_paths = (await db.execute(
        select(CourseMaterial.file_path).where(CourseMaterial.course_id == course_id)
    )).scalars().all()
    await db.delete(course)
    await db.flush()
    for path in file_paths:
        _remove_material_files(path)


@router.get("/{course_id}/materials")
async def get_course_materials(course_id: UUID, db: DB, admin: CurrentAdmin):
    from app.models.material import CourseMaterial
    result = await db.execute(
        select(CourseMaterial)
        .where(CourseMaterial.course_id == course_id)
        .order_by(CourseMaterial.sort_order)
    )
    return result.scalars().all()


@router.get("/{course_id}/tests")
async def get_course_tests(course_id: UUID, db: DB, admin: CurrentAdmin):
    """Тесты курса (варианты и языки) с числом вопросов."""
    from app.api.v1.tests import course_tests
    return await course_tests(db, course_id)


@router.post("/{course_id}/tests/import", status_code=201)
async def import_course_tests(
    course_id: UUID,
    db: DB,
    admin: CurrentAdmin,
    file: UploadFile = File(...),
    title: str | None = Form(None),
):
    """Загрузить тест из Word (.docx/.doc/.rtf) в вариант title.

    Вопросы на казахском и русском делятся на два теста варианта. Если тест
    варианта на этом языке уже есть — его вопросы заменяются, настройки
    остаются."""
    from fastapi.concurrency import run_in_threadpool
    from app.services.tests.importer import ImportError_, import_file, parse_test_file

    if not (await db.execute(select(Course.id).where(Course.id == course_id))).scalar_one_or_none():
        raise NotFoundError("Курс не найден")
    data = await file.read()
    try:
        questions = await run_in_threadpool(parse_test_file, file.filename or "", data)
        return await import_file(db, course_id, questions, title=title)
    except ImportError_ as e:
        raise HTTPException(status_code=422, detail=str(e))

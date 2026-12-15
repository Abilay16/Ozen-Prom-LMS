from datetime import date
from uuid import UUID
from typing import Literal, Optional
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, UploadFile, File
from sqlalchemy import select

from app.api.deps import CurrentAdmin, CurrentSuperAdmin, org_scope_id, DB
from app.models.batch import TrainingBatch, BatchStatus
from app.models.discipline import Discipline
from app.core.exceptions import ConflictError, NotFoundError

router = APIRouter()


StaffCategory = Literal["itr", "workers"]


class BatchCreate(BaseModel):
    # Название необязательно: поток однозначно определяется номером (П-0042),
    # а без названия оно собирается из дисциплин и дат.
    name: Optional[str] = None
    discipline_ids: list[UUID] = []
    staff_category: Optional[StaffCategory] = None
    notes: Optional[str] = None
    start_date: Optional[date] = None
    exam_date: Optional[date] = None


class BatchUpdate(BaseModel):
    name: Optional[str] = None
    staff_category: Optional[StaffCategory] = None
    notes: Optional[str] = None
    start_date: Optional[date] = None
    exam_date: Optional[date] = None


def _visible_to_org(org_id):
    """Поток виден просмотру организации, если он её целиком или в нём есть
    хоть один её сотрудник (потоки бывают сборными из разных ПСП)."""
    from sqlalchemy import or_, exists
    from app.models.assignment import UserCourseAssignment
    from app.models.user import User
    return or_(
        TrainingBatch.organization_id == org_id,
        exists().where(
            UserCourseAssignment.batch_id == TrainingBatch.id,
            UserCourseAssignment.user_id == User.id,
            User.organization_id == org_id,
        ),
    )


def _fmt(d: date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else ""


def _auto_name(disc_names: list[str], start: date | None, exam: date | None) -> str:
    parts = [", ".join(disc_names) or "Поток"]
    if start and exam and start != exam:
        parts.append(f"{start.strftime('%d.%m')}–{_fmt(exam)}")
    elif start or exam:
        parts.append(_fmt(exam or start))
    return " · ".join(parts)


def _batch_out(b: TrainingBatch, disc_names: list[str]) -> dict:
    return {
        "id": b.id,
        "number": b.number,
        "code": b.code,
        "name": b.name,
        "status": b.status,
        "discipline_ids": b.discipline_ids,
        "discipline_names": disc_names,
        "start_date": b.start_date,
        "exam_date": b.exam_date,
        "created_at": b.created_at,
        "notes": b.notes,
        "staff_category": b.staff_category,
    }


@router.get("")
async def list_batches(db: DB, admin: CurrentAdmin):  # all admins can read
    q = select(TrainingBatch).order_by(TrainingBatch.created_at.desc())
    org_id = org_scope_id(admin)
    if org_id:
        q = q.where(_visible_to_org(org_id))
    result = await db.execute(q)
    batches = result.scalars().all()

    # Collect all discipline IDs in one query
    all_disc_ids = set()
    for b in batches:
        if b.discipline_ids:
            for did in b.discipline_ids:
                all_disc_ids.add(did)

    disc_map: dict = {}
    if all_disc_ids:
        disc_result = await db.execute(
            select(Discipline).where(Discipline.id.in_(list(all_disc_ids)))
        )
        for d in disc_result.scalars().all():
            disc_map[str(d.id)] = d.name

    # Сколько человек в потоке (по назначениям — сюда попадают и те, кто
    # проходит обучение повторно, а не только впервые созданные в потоке).
    from sqlalchemy import func
    from app.models.assignment import UserCourseAssignment
    counts = dict((await db.execute(
        select(UserCourseAssignment.batch_id, func.count(func.distinct(UserCourseAssignment.user_id)))
        .where(UserCourseAssignment.batch_id.in_([b.id for b in batches]))
        .group_by(UserCourseAssignment.batch_id)
    )).all()) if batches else {}

    out = []
    for b in batches:
        disc_names = [disc_map[str(did)] for did in (b.discipline_ids or []) if str(did) in disc_map]
        out.append({**_batch_out(b, disc_names), "people_count": counts.get(b.id, 0)})
    return out


@router.post("", status_code=201)
async def create_batch(body: BatchCreate, db: DB, admin: CurrentSuperAdmin):
    if body.start_date and body.exam_date and body.exam_date < body.start_date:
        raise HTTPException(status_code=422, detail="Дата экзамена раньше начала обучения")
    disc_names = []
    if body.discipline_ids:
        disc_names = [d.name for d in (await db.execute(
            select(Discipline).where(Discipline.id.in_(body.discipline_ids)).order_by(Discipline.name)
        )).scalars().all()]
    name = " ".join((body.name or "").split()) or _auto_name(disc_names, body.start_date, body.exam_date)
    batch = TrainingBatch(
        name=name,
        notes=body.notes,
        discipline_ids=[str(did) for did in body.discipline_ids],
        staff_category=body.staff_category,
        start_date=body.start_date,
        exam_date=body.exam_date,
        created_by_id=admin.id,
    )
    db.add(batch)
    await db.flush()
    await db.refresh(batch)  # номер выдаёт база
    return _batch_out(batch, disc_names)


@router.patch("/{batch_id}")
async def update_batch(batch_id: UUID, body: BatchUpdate, db: DB, admin: CurrentSuperAdmin):
    batch = (await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))).scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        name = " ".join((data["name"] or "").split())
        if name:
            batch.name = name
    for k in ("notes", "start_date", "exam_date"):
        if k in data:
            setattr(batch, k, data[k])
    if batch.start_date and batch.exam_date and batch.exam_date < batch.start_date:
        raise HTTPException(status_code=422, detail="Дата экзамена раньше начала обучения")
    switched = 0
    if "staff_category" in data and data["staff_category"] != batch.staff_category:
        batch.staff_category = data["staff_category"]
        switched = await _switch_category_courses(db, batch)
    return {"ok": True, "switched": switched}


async def _switch_category_courses(db, batch: TrainingBatch) -> int:
    """Сменили категорию потока — кто ещё не начинал, получает курс новой
    категории. Начатые и сданные не трогаем."""
    from app.models.assignment import UserCourseAssignment, AssignmentStatus
    from app.models.user import User
    from app.services.positions.normalizer import normalize_position, find_course_for_position
    rows = (await db.execute(
        select(UserCourseAssignment, User.position_raw).join(User, User.id == UserCourseAssignment.user_id)
        .where(UserCourseAssignment.batch_id == batch.id,
               UserCourseAssignment.status == AssignmentStatus.assigned)
    )).all()
    switched = 0
    for a, position in rows:
        course = await find_course_for_position(db, a.discipline_id, normalize_position(position or ""),
                                                batch.staff_category)
        if course and course.id != a.course_id:
            a.course_id = course.id
            switched += 1
    await db.flush()
    return switched


@router.get("/{batch_id}")
async def get_batch(batch_id: UUID, db: DB, admin: CurrentAdmin):  # all admins can read
    from app.models.import_row import ImportRow
    result = await db.execute(
        select(TrainingBatch).where(TrainingBatch.id == batch_id)
    )
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    org_id = org_scope_id(admin)
    if org_id and not (await db.execute(
        select(TrainingBatch.id).where(TrainingBatch.id == batch_id, _visible_to_org(org_id))
    )).first():
        raise NotFoundError("Поток не найден")
    # Count import rows
    rows_result = await db.execute(
        select(ImportRow).where(ImportRow.batch_id == batch_id)
    )
    rows = rows_result.scalars().all()
    disc_names_detail = []
    if batch.discipline_ids:
        disc_result = await db.execute(
            select(Discipline).where(Discipline.id.in_(batch.discipline_ids))
        )
        disc_names_detail = [
            {"id": str(d.id), "name": d.name}
            for d in disc_result.scalars().all()
        ]
    return {
        **_batch_out(batch, [d["name"] for d in disc_names_detail]),
        "disciplines": disc_names_detail,
        "excel_file_path": batch.excel_file_path,
        "row_summary": {
            "total": len(rows),
            "ok": sum(1 for r in rows if str(r.status) in ("ok", "ImportRowStatus.ok")),
            "duplicate": sum(1 for r in rows if "duplicate" in str(r.status)),
            "error": sum(1 for r in rows if "error" in str(r.status)),
            "manual_review": sum(1 for r in rows if "manual_review" in str(r.status)),
        },
    }


@router.delete("/{batch_id}", status_code=204)
async def delete_batch(batch_id: UUID, db: DB, admin: CurrentSuperAdmin, deactivate_users: bool = False):
    """Удалить поток (ошибочно созданный). Поток с историей — кто-то уже
    проходил тест или по нему есть протокол — удалить нельзя: удостоверения и
    протоколы потеряли бы связь «из какого потока»."""
    from sqlalchemy import func
    from app.models.user import User
    from app.models.assignment import UserCourseAssignment, AssignmentStatus
    from app.models.protocol import Protocol
    result = await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")

    started = (await db.execute(select(func.count()).select_from(UserCourseAssignment).where(
        UserCourseAssignment.batch_id == batch_id,
        UserCourseAssignment.status != AssignmentStatus.assigned,
    ))).scalar()
    protocols = (await db.execute(select(func.count()).select_from(Protocol).where(Protocol.batch_id == batch_id))).scalar()
    if started or protocols:
        raise ConflictError(
            f"В потоке {batch.code} уже есть результаты обучения"
            + (f" и протоколы ({protocols})" if protocols else "")
            + " — удалить его нельзя, это сотрёт историю."
        )

    member_ids = set((await db.execute(
        select(UserCourseAssignment.user_id).where(UserCourseAssignment.batch_id == batch_id)
    )).scalars().all())
    if deactivate_users and member_ids:
        # Только тех, у кого нет других потоков: человек мог прийти сюда на
        # продление и сейчас учиться где-то ещё.
        elsewhere = set((await db.execute(
            select(UserCourseAssignment.user_id).where(
                UserCourseAssignment.user_id.in_(member_ids),
                UserCourseAssignment.batch_id != batch_id,
            )
        )).scalars().all())
        for u in (await db.execute(select(User).where(User.id.in_(member_ids - elsewhere)))).scalars().all():
            u.is_active = False
    # Назначения потока — только «назначен», без истории: удаляем вместе с ним.
    from sqlalchemy import delete as sa_delete
    await db.execute(sa_delete(UserCourseAssignment).where(UserCourseAssignment.batch_id == batch_id))
    await db.delete(batch)


@router.post("/{batch_id}/upload-excel")
async def upload_excel(batch_id: UUID, db: DB, admin: CurrentSuperAdmin, file: UploadFile = File(...)):
    import os, aiofiles
    from app.core.config import settings

    result = await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")

    upload_dir = os.path.join(settings.STORAGE_LOCAL_PATH, "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    # Имя файла от клиента в путь не подставляем (каталоги/«..» в имени давали 500).
    ext = os.path.splitext(file.filename or "")[1].lower() or ".xlsx"
    file_path = os.path.join(upload_dir, f"batch_{batch_id}{ext}")

    async with aiofiles.open(file_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    batch.excel_file_path = file_path
    batch.status = BatchStatus.processing
    return {"ok": True}


@router.post("/{batch_id}/preview-import")
async def preview_import(batch_id: UUID, db: DB, admin: CurrentSuperAdmin):
    from app.services.imports.parser import ImportParserService

    result = await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    if not batch.excel_file_path:
        raise NotFoundError("Для потока не загружен Excel-файл")

    service = ImportParserService()
    preview = service.parse_preview(batch.excel_file_path)

    # Корпоративная установка: ПСП — только из справочника. Показываем
    # незнакомые ещё до подтверждения, чтобы поправить файл заранее.
    from app.core.config import settings
    if not settings.ORG_AUTO_CREATE and not preview.get("parse_error"):
        from app.services.users.matching import find_org
        known: dict[str, bool] = {}
        for row in preview["rows"]:
            if row["status"] == "error":
                continue
            name = row.get("organization", "")
            if not name and batch.organization_id:
                continue
            if name not in known:
                known[name] = bool(name) and (await find_org(db, name)) is not None
            if not known[name]:
                row["warnings"].append(f"ПСП «{name}» нет в справочнике" if name else "Не указано ПСП")
                row["status"] = "manual_review"
        for k in ("ok", "manual_review", "error"):
            preview[k] = sum(1 for r in preview["rows"] if r["status"] == k)
    return preview


@router.post("/{batch_id}/confirm-import")
async def confirm_import(batch_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """Confirm import: create users, assign courses."""
    from app.services.imports.row_processor import ImportRowProcessor

    # Блокировка + проверка статуса: повторное подтверждение (двойной клик,
    # повтор после обрыва сети) раньше прогоняло файл заново — все строки
    # становились «дубликатами», и логины/пароли больше не показывались.
    result = await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id).with_for_update())
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    if not batch.excel_file_path:
        raise NotFoundError("Для потока не загружен Excel-файл")
    if batch.status != BatchStatus.processing:
        raise ConflictError("Этот файл уже импортирован. Чтобы добавить сотрудников, загрузите новый файл.")

    processor = ImportRowProcessor(db)
    summary = await processor.process_batch(batch)
    if "error" in summary:
        raise HTTPException(status_code=422, detail=summary["error"])
    batch.status = BatchStatus.completed
    return summary


class ManualUserAdd(BaseModel):
    full_name: str
    position: str = ""
    organization: str = ""
    personnel_number: str = ""


@router.post("/{batch_id}/add-user", status_code=201)
async def add_user_manually(batch_id: UUID, body: ManualUserAdd, db: DB, admin: CurrentSuperAdmin):
    """Добавить одного сотрудника в поток и назначить курсы. Если человек уже
    есть в системе (повторное обучение) — добавляется он же, с прежним логином."""
    from fastapi import HTTPException
    from app.core.config import settings
    from app.services.users.factory import UserFactoryService
    from app.services.positions.normalizer import normalize_position, find_course_for_position
    from app.services.users.matching import find_existing_user, get_or_create_org, clean_personnel_number
    from app.models.assignment import UserCourseAssignment, AssignmentStatus

    result = await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))
    batch = result.scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")

    full_name = " ".join(body.full_name.split())
    position_raw = body.position.strip()
    org_name = body.organization.strip()
    pn = clean_personnel_number(body.personnel_number)

    if not full_name:
        raise HTTPException(status_code=422, detail="ФИО не может быть пустым")

    org = await get_or_create_org(db, org_name, allow_create=settings.ORG_AUTO_CREATE)
    if org_name and not org:
        raise HTTPException(status_code=422, detail=f"Организации «{org_name}» нет в справочнике. Выберите из списка.")
    org_id = org.id if org else batch.organization_id
    if not settings.ORG_AUTO_CREATE and not org_id:
        raise HTTPException(status_code=422, detail="Укажите ПСП сотрудника")

    norm_name = UserFactoryService.normalize_full_name(full_name)
    norm_position = normalize_position(position_raw)

    user = await find_existing_user(db, norm_name, org_id, pn)
    existing = user is not None
    if existing:
        plain_password = user.plain_password or "прежний"
        if not user.is_active:
            user.is_active = True
        if position_raw and position_raw != (user.position_raw or ""):
            user.position_raw = position_raw  # должность могла смениться
        norm_position = normalize_position(user.position_raw or "")
    else:
        user_factory = UserFactoryService(db)
        user, plain_password = await user_factory.create_user(
            full_name=full_name,
            organization_id=org_id,
            position_raw=position_raw,
            batch_id=batch.id,
            personnel_number=pn,
        )
        # Как и при импорте из Excel: пароль виден админу в списке пользователей.
        user.plain_password = plain_password

    # Assign courses for each discipline in the batch
    batch_disciplines: list[Discipline] = []
    for did in (batch.discipline_ids or []):
        r = await db.execute(select(Discipline).where(Discipline.id == did))
        d = r.scalar_one_or_none()
        if d:
            batch_disciplines.append(d)

    in_batch = set((await db.execute(
        select(UserCourseAssignment.discipline_id).where(
            UserCourseAssignment.user_id == user.id, UserCourseAssignment.batch_id == batch.id)
    )).scalars().all())
    if existing and batch_disciplines and in_batch.issuperset(d.id for d in batch_disciplines):
        raise HTTPException(status_code=409, detail=f"«{user.full_name}» уже в этом потоке")

    assigned_courses = []
    for disc in batch_disciplines:
        if disc.id in in_batch:
            continue
        course = await find_course_for_position(db, disc.id, norm_position, batch.staff_category)
        if course:
            db.add(UserCourseAssignment(
                user_id=user.id, course_id=course.id,
                discipline_id=disc.id, batch_id=batch.id,
                status=AssignmentStatus.assigned,
            ))
            assigned_courses.append(f"{disc.name}: {course.name}")

    await db.flush()
    return {
        "user_id": str(user.id),
        "full_name": user.full_name,
        "login": user.login,
        "password": plain_password,
        "organization": org.name if org else org_name,
        "position": user.position_raw or position_raw,
        "courses": ", ".join(assigned_courses) or "—",
        "existing": existing,
    }


class AddExistingUsers(BaseModel):
    user_ids: list[UUID]


async def add_users_to_batch(db, batch: TrainingBatch, users: list) -> dict:
    """Назначить сотрудникам курсы всех дисциплин потока по их должности.
    Кто уже в потоке по всем дисциплинам — пропускается; отключённые
    включаются."""
    from app.models.assignment import UserCourseAssignment, AssignmentStatus
    from app.services.positions.normalizer import normalize_position, find_course_for_position

    disciplines = (await db.execute(
        select(Discipline).where(Discipline.id.in_(batch.discipline_ids or []))
    )).scalars().all() if batch.discipline_ids else []
    if not disciplines:
        raise HTTPException(status_code=422, detail="У потока не выбраны виды обучения")

    in_batch = {}
    for uid, did in (await db.execute(
        select(UserCourseAssignment.user_id, UserCourseAssignment.discipline_id)
        .where(UserCourseAssignment.batch_id == batch.id)
    )).all():
        in_batch.setdefault(uid, set()).add(did)

    added, already, no_course = 0, 0, []
    for user in users:
        have = in_batch.get(user.id, set())
        todo = [d for d in disciplines if d.id not in have]
        if not todo:
            already += 1
            continue
        if not user.is_active:
            user.is_active = True
        norm = normalize_position(user.position_raw or "")
        got = 0
        for disc in todo:
            course = await find_course_for_position(db, disc.id, norm, batch.staff_category)
            if course:
                db.add(UserCourseAssignment(
                    user_id=user.id, course_id=course.id, discipline_id=disc.id,
                    batch_id=batch.id, status=AssignmentStatus.assigned,
                ))
                got += 1
        if got:
            added += 1
            in_batch.setdefault(user.id, set()).update(d.id for d in todo)
        else:
            no_course.append(user.full_name)
    # Люди в потоке есть — он больше не черновик (как после загрузки Excel).
    if added and batch.status == BatchStatus.draft:
        batch.status = BatchStatus.completed
    await db.flush()
    return {"added": added, "already": already, "no_course": no_course}


@router.post("/{batch_id}/add-users")
async def add_existing_users(batch_id: UUID, body: AddExistingUsers, db: DB, admin: CurrentSuperAdmin):
    """Добавить в поток уже существующих сотрудников (из списка «Продление»
    или поиском по базе)."""
    from app.models.user import User

    batch = (await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))).scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    users = (await db.execute(select(User).where(User.id.in_(body.user_ids)))).scalars().all()
    result = await add_users_to_batch(db, batch, users)
    return {**result, "not_found": len(body.user_ids) - len(users)}


class AddDisciplines(BaseModel):
    discipline_ids: list[UUID]


@router.post("/{batch_id}/disciplines")
async def add_batch_disciplines(batch_id: UUID, body: AddDisciplines, db: DB, admin: CurrentSuperAdmin):
    """Добавить вид обучения в действующий поток: люди потока получают курс
    новой дисциплины по своей должности — с теми же логинами, без нового
    потока и повторного импорта."""
    from app.models.user import User
    from app.models.import_row import ImportRow
    from app.models.assignment import UserCourseAssignment, AssignmentStatus
    from app.services.positions.normalizer import normalize_position, find_course_for_position

    batch = (await db.execute(
        select(TrainingBatch).where(TrainingBatch.id == batch_id).with_for_update()
    )).scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    have = {str(d) for d in (batch.discipline_ids or [])}
    new_ids = [d for d in dict.fromkeys(body.discipline_ids) if str(d) not in have]
    if not new_ids:
        raise HTTPException(status_code=422, detail="Эти виды обучения уже есть в потоке")
    disciplines = (await db.execute(
        select(Discipline).where(Discipline.id.in_(new_ids), Discipline.is_active.is_(True))
    )).scalars().all()
    if len(disciplines) != len(new_ids):
        raise HTTPException(status_code=422, detail="Вид обучения не найден или в архиве")

    # Участники потока: у кого есть назначения в нём, и кто пришёл импортом,
    # но остался без курса (их новая дисциплина тоже касается).
    member_ids = set((await db.execute(
        select(UserCourseAssignment.user_id).where(UserCourseAssignment.batch_id == batch_id)
    )).scalars().all()) | set((await db.execute(
        select(ImportRow.user_id).where(ImportRow.batch_id == batch_id, ImportRow.user_id.is_not(None))
    )).scalars().all())
    users = (await db.execute(
        select(User).where(User.id.in_(member_ids), User.is_active.is_(True)).order_by(User.full_name)
    )).scalars().all() if member_ids else []

    already = set((await db.execute(
        select(UserCourseAssignment.user_id, UserCourseAssignment.discipline_id).where(
            UserCourseAssignment.batch_id == batch_id,
            UserCourseAssignment.discipline_id.in_(new_ids))
    )).all())
    assigned, no_course = 0, []
    for user in users:
        norm = normalize_position(user.position_raw or "")
        for disc in disciplines:
            if (user.id, disc.id) in already:
                continue
            course = await find_course_for_position(db, disc.id, norm, batch.staff_category)
            if course:
                db.add(UserCourseAssignment(
                    user_id=user.id, course_id=course.id, discipline_id=disc.id,
                    batch_id=batch.id, status=AssignmentStatus.assigned,
                ))
                assigned += 1
            else:
                no_course.append(f"{user.full_name} — {disc.name}")

    # Список дисциплин потока — новым списком, чтобы JSON-поле точно сохранилось.
    batch.discipline_ids = [*(batch.discipline_ids or []), *(str(d.id) for d in disciplines)]
    await db.flush()
    return {
        "added": [d.name for d in disciplines],
        "people": len(users),
        "assigned": assigned,
        "no_course": no_course,
        "inactive": len(member_ids) - len(users),
    }


@router.post("/{batch_id}/users/{user_id}/rematch-courses", status_code=200)
async def rematch_user_courses(batch_id: UUID, user_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """Re-run course matching for one batch member against the batch's current
    disciplines/courses. Useful after an admin fixes a course's target_positions
    (or adds a new course) to cover a position that didn't match at import/add
    time — without this, such a user would be stuck with zero course
    assignments forever and could never appear in a protocol."""
    from app.services.positions.normalizer import normalize_position, find_course_for_position
    from app.models.user import User
    from app.models.assignment import UserCourseAssignment, AssignmentStatus

    batch = (await db.execute(select(TrainingBatch).where(TrainingBatch.id == batch_id))).scalar_one_or_none()
    if not batch:
        raise NotFoundError("Поток не найден")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("Пользователь не найден")

    norm_position = normalize_position(user.position_raw or "")

    # Только назначения ЭТОГО потока: при повторном обучении (через год) у
    # человека есть та же дисциплина из прошлого потока — раньше из-за этого
    # курс в новом потоке не назначался никогда.
    existing_res = await db.execute(
        select(UserCourseAssignment).where(
            UserCourseAssignment.user_id == user_id, UserCourseAssignment.batch_id == batch_id)
    )
    covered_discipline_ids = {a.discipline_id for a in existing_res.scalars().all()}

    assigned_courses = []
    for did in (batch.discipline_ids or []):
        if did in covered_discipline_ids:
            continue
        disc = (await db.execute(select(Discipline).where(Discipline.id == did))).scalar_one_or_none()
        if not disc:
            continue
        course = await find_course_for_position(db, disc.id, norm_position, batch.staff_category)
        if course:
            db.add(UserCourseAssignment(
                user_id=user.id, course_id=course.id,
                discipline_id=disc.id, batch_id=batch.id,
                status=AssignmentStatus.assigned,
            ))
            assigned_courses.append(f"{disc.name}: {course.name}")

    await db.flush()
    return {"courses": ", ".join(assigned_courses) or "—"}


# ── Сотрудники потока: список и «убрать из потока» ────────────────────────────

_STATUS_RU = {"assigned": "не начал", "in_progress": "в процессе", "passed": "сдал", "failed": "не сдал"}


async def _member_blockers(db, batch_id: UUID, user_ids: set) -> dict:
    """Почему человека нельзя убрать: протокол по потоку уже на подписи /
    подписан или ему выдано удостоверение. {user_id: причина}."""
    from app.models.protocol import Protocol, ProtocolParticipant, ProtocolStatus
    if not user_ids:
        return {}
    rows = (await db.execute(
        select(ProtocolParticipant.user_id, Protocol.protocol_number, Protocol.status, ProtocolParticipant.id)
        .join(Protocol, Protocol.id == ProtocolParticipant.protocol_id)
        .where(Protocol.batch_id == batch_id, ProtocolParticipant.user_id.in_(user_ids))
    )).all()
    out = {}
    for uid, number, status, _ in rows:
        if status != ProtocolStatus.draft:
            out[uid] = f"в протоколе № {number}, который уже отправлен на подпись или подписан"
    return out


@router.get("/{batch_id}/members")
async def list_batch_members(batch_id: UUID, db: DB, admin: CurrentAdmin):
    """Сотрудники потока с их курсами — для списка на странице потока."""
    from sqlalchemy import func
    from app.models.assignment import UserCourseAssignment
    from app.models.attempt import TestAttempt
    from app.models.course import Course
    from app.models.organization import Organization
    from app.models.user import User

    if not (await db.execute(select(TrainingBatch.id).where(TrainingBatch.id == batch_id))).first():
        raise NotFoundError("Поток не найден")
    q = (
        select(UserCourseAssignment, User, Course.name, Organization)
        .join(User, User.id == UserCourseAssignment.user_id)
        .join(Course, Course.id == UserCourseAssignment.course_id)
        .outerjoin(Organization, Organization.id == User.organization_id)
        .where(UserCourseAssignment.batch_id == batch_id)
        .order_by(User.full_name, Course.name)
    )
    org_id = org_scope_id(admin)
    if org_id:
        q = q.where(User.organization_id == org_id)
    rows = (await db.execute(q)).all()

    attempts = dict((await db.execute(
        select(TestAttempt.user_id, func.count())
        .join(UserCourseAssignment, UserCourseAssignment.id == TestAttempt.assignment_id)
        .where(UserCourseAssignment.batch_id == batch_id).group_by(TestAttempt.user_id)
    )).all())
    best = dict((await db.execute(
        select(TestAttempt.assignment_id, func.max(TestAttempt.score_percent))
        .join(UserCourseAssignment, UserCourseAssignment.id == TestAttempt.assignment_id)
        .where(UserCourseAssignment.batch_id == batch_id).group_by(TestAttempt.assignment_id)
    )).all())
    members: dict = {}
    for a, u, course_name, org in rows:
        m = members.setdefault(u.id, {
            "user_id": str(u.id), "full_name": u.full_name, "login": u.login,
            "personnel_number": u.personnel_number, "position": u.position_raw,
            "organization": (org.short_name or org.name) if org else None,
            "is_active": u.is_active, "courses": [], "attempts": attempts.get(u.id, 0),
        })
        status = a.status.value if hasattr(a.status, "value") else str(a.status)
        m["courses"].append({
            "assignment_id": str(a.id), "name": course_name, "status": status,
            "status_label": "на пересдаче" if status == "assigned" and best.get(a.id) is not None
                            else _STATUS_RU.get(status, status),
            "best_score": best.get(a.id),
        })
    blockers = await _member_blockers(db, batch_id, set(members))
    for uid, m in members.items():
        reason = blockers.get(uid) or (
            "уже сдал — включите его в протокол" if any(c["status"] == "passed" for c in m["courses"]) else None)
        m["can_remove"] = reason is None
        m["remove_blocked_reason"] = reason
    return list(members.values())


@router.delete("/{batch_id}/users/{user_id}")
async def remove_batch_member(batch_id: UUID, user_id: UUID, db: DB, admin: CurrentSuperAdmin):
    """Убрать сотрудника из потока (не пришёл: больничный, отпуск…).

    Снимаются его курсы этого потока и строка в черновике протокола потока.
    Учётная запись остаётся — человека можно добавить в следующий поток.
    Нельзя, если он уже сдал или попал в протокол на подписи/подписанный."""
    from sqlalchemy import delete as sa_delete, func
    from app.models.assignment import UserCourseAssignment, AssignmentStatus
    from app.models.attempt import TestAttempt
    from app.models.protocol import Protocol, ProtocolParticipant
    from app.models.user import User

    assignments = (await db.execute(select(UserCourseAssignment).where(
        UserCourseAssignment.batch_id == batch_id, UserCourseAssignment.user_id == user_id,
    ))).scalars().all()
    if not assignments:
        raise NotFoundError("Сотрудника нет в этом потоке")
    reason = (await _member_blockers(db, batch_id, {user_id})).get(user_id)
    if not reason and any(a.status == AssignmentStatus.passed for a in assignments):
        reason = "уже сдал — включите его в протокол"
    if reason:
        raise ConflictError(f"Убрать нельзя: {reason}.")

    ids = [a.id for a in assignments]
    attempts = (await db.execute(
        select(func.count()).select_from(TestAttempt).where(TestAttempt.assignment_id.in_(ids))
    )).scalar()
    drafts = (await db.execute(
        select(ProtocolParticipant.id).join(Protocol, Protocol.id == ProtocolParticipant.protocol_id)
        .where(Protocol.batch_id == batch_id, ProtocolParticipant.user_id == user_id)
    )).scalars().all()
    if drafts:
        await db.execute(sa_delete(ProtocolParticipant).where(ProtocolParticipant.id.in_(drafts)))
    # Попытки привязаны к назначению и удаляются вместе с ним (каскад).
    await db.execute(sa_delete(UserCourseAssignment).where(UserCourseAssignment.id.in_(ids)))

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    if user.batch_id == batch_id:
        # «Текущий поток» человека — последний из оставшихся.
        user.batch_id = (await db.execute(
            select(UserCourseAssignment.batch_id).where(
                UserCourseAssignment.user_id == user_id, UserCourseAssignment.batch_id.isnot(None))
            .order_by(UserCourseAssignment.assigned_at.desc()).limit(1)
        )).scalar_one_or_none()
    await db.flush()
    return {"removed_courses": len(ids), "removed_attempts": attempts, "removed_from_protocols": len(drafts)}

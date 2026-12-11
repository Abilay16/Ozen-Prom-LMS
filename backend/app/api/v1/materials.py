from uuid import UUID
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, HTTPException
from sqlalchemy import select
from pydantic import BaseModel, Field

from app.api.deps import CurrentSuperAdmin as CurrentAdmin, DB
from app.models.course import Course
from app.models.material import CourseMaterial, CourseMaterialFolder, MaterialType
from app.core.exceptions import NotFoundError, ValidationError

router = APIRouter()

_OFFICE_EXTENSIONS = {'.ppt', '.pptx', '.doc', '.docx'}


def _convert_to_pdf(file_path: str) -> None:
    """Convert office file to PDF using LibreOffice headless. Runs as a background task after upload."""
    import os, subprocess
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in _OFFICE_EXTENSIONS:
        return
    import shutil, tempfile
    out_dir = os.path.dirname(file_path)
    # Свой профиль LibreOffice на каждую конвертацию: с общим профилем вторая
    # одновременная конвертация тихо проваливалась (профиль заблокирован).
    profile_dir = tempfile.mkdtemp(prefix="lo_profile_")
    try:
        subprocess.run(
            ['libreoffice', '--headless', '--norestore',
             f'-env:UserInstallation=file://{profile_dir}',
             '--convert-to', 'pdf', '--outdir', out_dir, file_path],
            timeout=180,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, 'HOME': profile_dir},
        )
    except Exception:
        pass  # Conversion failed silently — file still uploaded, just no inline preview
    finally:
        shutil.rmtree(profile_dir, ignore_errors=True)


def _remove_material_files(file_path: str | None) -> None:
    """Файл материала и его PDF-копия для просмотра."""
    import os
    if not file_path:
        return
    for path in {file_path, os.path.splitext(file_path)[0] + '.pdf'}:
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


@router.post("/courses/{course_id}", status_code=201)
async def add_material(
    course_id: UUID,
    db: DB,
    admin: CurrentAdmin,
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    material_type: MaterialType = Form(...),
    url: Optional[str] = Form(None),
    sort_order: int = Form(0),
    folder_id: Optional[UUID] = Form(None),
    file: Optional[UploadFile] = File(None),
):
    import os, aiofiles
    from app.core.config import settings

    file_path = None
    file_size = None

    if not (await db.execute(select(Course.id).where(Course.id == course_id))).scalar_one_or_none():
        raise NotFoundError("Курс не найден")
    if folder_id:
        await _folder_or_404(db, folder_id, course_id)
    if not sort_order:
        sort_order = await _next_sort_order(db, course_id)

    if file:
        import uuid
        mat_dir = os.path.join(settings.STORAGE_LOCAL_PATH, "materials", str(course_id))
        os.makedirs(mat_dir, exist_ok=True)
        # Use UUID filename to avoid Cyrillic/special chars breaking nginx X-Accel-Redirect
        ext = os.path.splitext(file.filename)[1].lower() if file.filename else ''
        safe_name = str(uuid.uuid4()) + ext
        file_path = os.path.join(mat_dir, safe_name)
        # Пишем на диск кусками: раньше файл (видео до 500 МБ) целиком
        # читался в память сервера.
        max_bytes = settings.MAX_MATERIAL_SIZE_MB * 1024 * 1024
        file_size = 0
        try:
            async with aiofiles.open(file_path, "wb") as f:
                while chunk := await file.read(1024 * 1024):
                    file_size += len(chunk)
                    if file_size > max_bytes:
                        raise HTTPException(413, f"Файл слишком большой (макс. {settings.MAX_MATERIAL_SIZE_MB} МБ)")
                    await f.write(chunk)
        except BaseException:
            _remove_material_files(file_path)
            raise

        # Queue PDF conversion for office files (runs after response is sent)
        if ext in _OFFICE_EXTENSIONS:
            background_tasks.add_task(_convert_to_pdf, file_path)

    material = CourseMaterial(
        course_id=course_id,
        title=title,
        material_type=material_type,
        file_path=file_path,
        url=url,
        file_size_bytes=file_size,
        sort_order=sort_order,
        folder_id=folder_id,
    )
    db.add(material)
    await db.flush()
    return material


@router.patch("/{material_id}")
async def update_material(material_id: UUID, data: dict, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(CourseMaterial).where(CourseMaterial.id == material_id))
    mat = result.scalar_one_or_none()
    if not mat:
        raise NotFoundError("Материал не найден")
    allowed = {"title", "url", "sort_order"}
    for k, v in data.items():
        if k in allowed:
            setattr(mat, k, v)
    if "folder_id" in data:
        folder_id = UUID(str(data["folder_id"])) if data["folder_id"] else None
        if folder_id:
            await _folder_or_404(db, folder_id, mat.course_id)
        mat.folder_id = folder_id
    return mat


@router.delete("/{material_id}", status_code=204)
async def delete_material(material_id: UUID, db: DB, admin: CurrentAdmin):
    result = await db.execute(select(CourseMaterial).where(CourseMaterial.id == material_id))
    mat = result.scalar_one_or_none()
    if not mat:
        raise NotFoundError("Материал не найден")
    file_path = mat.file_path
    await db.delete(mat)
    await db.flush()
    # Раньше файл оставался на диске навсегда (видео — сотни мегабайт).
    _remove_material_files(file_path)


# ── Папки материалов ──────────────────────────────────────────────────────────

class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class FolderPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)


class MoveMaterials(BaseModel):
    material_ids: list[UUID]
    folder_id: Optional[UUID] = None  # None — «без папки»


class Reorder(BaseModel):
    ids: list[UUID]


async def _folder_or_404(db, folder_id: UUID, course_id: UUID | None = None) -> CourseMaterialFolder:
    folder = (await db.execute(
        select(CourseMaterialFolder).where(CourseMaterialFolder.id == folder_id)
    )).scalar_one_or_none()
    if not folder or (course_id and folder.course_id != course_id):
        raise NotFoundError("Папка не найдена")
    return folder


async def _next_sort_order(db, course_id: UUID) -> int:
    from sqlalchemy import func
    return (await db.execute(
        select(func.coalesce(func.max(CourseMaterial.sort_order), 0)).where(CourseMaterial.course_id == course_id)
    )).scalar_one() + 1


def folder_out(f: CourseMaterialFolder) -> dict:
    return {"id": str(f.id), "course_id": str(f.course_id), "name": f.name, "sort_order": f.sort_order}


@router.get("/courses/{course_id}/folders")
async def list_folders(course_id: UUID, db: DB, admin: CurrentAdmin):
    rows = (await db.execute(
        select(CourseMaterialFolder).where(CourseMaterialFolder.course_id == course_id)
        .order_by(CourseMaterialFolder.sort_order, CourseMaterialFolder.name)
    )).scalars().all()
    return [folder_out(f) for f in rows]


@router.post("/courses/{course_id}/folders", status_code=201)
async def create_folder(course_id: UUID, body: FolderIn, db: DB, admin: CurrentAdmin):
    from sqlalchemy import func
    if not (await db.execute(select(Course.id).where(Course.id == course_id))).scalar_one_or_none():
        raise NotFoundError("Курс не найден")
    name = body.name.strip()
    if not name:
        raise ValidationError("Введите название папки")
    last = (await db.execute(
        select(func.coalesce(func.max(CourseMaterialFolder.sort_order), 0))
        .where(CourseMaterialFolder.course_id == course_id)
    )).scalar_one()
    folder = CourseMaterialFolder(course_id=course_id, name=name, sort_order=last + 1)
    db.add(folder)
    await db.flush()
    return folder_out(folder)


@router.patch("/folders/{folder_id}")
async def rename_folder(folder_id: UUID, body: FolderPatch, db: DB, admin: CurrentAdmin):
    folder = await _folder_or_404(db, folder_id)
    if body.name is not None:
        if not body.name.strip():
            raise ValidationError("Введите название папки")
        folder.name = body.name.strip()
    return folder_out(folder)


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: UUID, db: DB, admin: CurrentAdmin):
    """Материалы папки остаются в курсе — без папки."""
    from sqlalchemy import update
    folder = await _folder_or_404(db, folder_id)
    await db.execute(update(CourseMaterial).where(CourseMaterial.folder_id == folder_id).values(folder_id=None))
    await db.delete(folder)


@router.post("/courses/{course_id}/folders/order")
async def reorder_folders(course_id: UUID, body: Reorder, db: DB, admin: CurrentAdmin):
    folders = {f.id: f for f in (await db.execute(
        select(CourseMaterialFolder).where(CourseMaterialFolder.course_id == course_id))).scalars()}
    for i, fid in enumerate(body.ids, 1):
        if fid in folders:
            folders[fid].sort_order = i
    return {"ok": True}


@router.post("/courses/{course_id}/order")
async def reorder_materials(course_id: UUID, body: Reorder, db: DB, admin: CurrentAdmin):
    """Новый порядок материалов (обычно — внутри одной папки)."""
    mats = {m.id: m for m in (await db.execute(
        select(CourseMaterial).where(CourseMaterial.course_id == course_id))).scalars()}
    for i, mid in enumerate(body.ids, 1):
        if mid in mats:
            mats[mid].sort_order = i
    return {"ok": True}


@router.post("/courses/{course_id}/move")
async def move_materials(course_id: UUID, body: MoveMaterials, db: DB, admin: CurrentAdmin):
    """Перенести материалы в папку (или убрать из папок)."""
    from sqlalchemy import update
    if body.folder_id:
        await _folder_or_404(db, body.folder_id, course_id)
    result = await db.execute(
        update(CourseMaterial)
        .where(CourseMaterial.course_id == course_id, CourseMaterial.id.in_(body.material_ids))
        .values(folder_id=body.folder_id)
    )
    return {"moved": result.rowcount}

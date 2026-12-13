"""
Загрузить в курсы тесты (варианты × языки) и учебные материалы из пакета.

Пакет — папка с manifest.json и файлами по относительным путям:
    {"<ключ>": {"match": "<часть названия курса>",
                "tests": [{"title": "Добыча" | null, "files": ["a/каз.docx", "a/рус.rtf"]}],
                "materials": ["b/Слайд 1.pptx", ...]}}

Тесты: каждый файл разбирается так же, как при загрузке из админки, вопросы
раскладываются по языкам; тест (вариант, язык) создаётся или его вопросы
заменяются. Тест, по которому уже есть попытки, НЕ трогается (замена вопросов
удалила бы ответы в истории) — о нём выводится предупреждение. Тесты курса,
которых нет в пакете и по которым нет попыток, удаляются. Проходной балл всех
тестов курса — --pass-score.

Материалы: файл с таким же названием в курсе уже есть — пропуск; иначе
копируется в хранилище, Office-файлы конвертируются в PDF для просмотра.
Существующие материалы не удаляются. Материал в манифесте может быть
{"path": ..., "folder": "Презентации"} — папка создаётся, если её нет; уже
загруженные материалы без папки раскладываются по папкам.

По умолчанию — только план (ничего не пишет). Запуск в контейнере backend:
    docker compose exec backend python scripts/load_course_content.py /app/storage/import/kuc
    docker compose exec backend python scripts/load_course_content.py /app/storage/import/kuc --apply
"""
import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete, func, select  # noqa: E402

from app.api.v1.materials import _OFFICE_EXTENSIONS, _convert_to_pdf  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401  — все модели для связей
from app.models.attempt import TestAttempt  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.discipline import Discipline  # noqa: E402
from app.models.material import CourseMaterial, CourseMaterialFolder, MaterialType  # noqa: E402
from app.models.test import LANGUAGES, Test, TestQuestion  # noqa: E402
from app.services.tests.importer import (  # noqa: E402
    _image_dir, _split, parse_test_file, replace_questions, validate_parsed,
)

MATERIAL_TYPES = {
    ".pdf": MaterialType.pdf, ".mp4": MaterialType.video_file,
    ".png": MaterialType.image, ".jpg": MaterialType.image, ".jpeg": MaterialType.image,
}


def material_title(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()[:255]


async def find_course(db, match: str, create: dict | None) -> Course | None:
    rows = (await db.execute(
        select(Course).where(Course.name.ilike(f"%{match}%"))
    )).scalars().all()
    if len(rows) == 1:
        return rows[0]
    if rows:
        sys.exit(f"«{match}»: подходит несколько курсов — {[c.name for c in rows]}")
    if create is None:
        names = (await db.execute(select(Course.name).order_by(Course.name))).scalars().all()
        sys.exit(f"«{match}»: курс не найден. Курсы в базе: {names}")
    discipline = (await db.execute(select(Discipline).limit(1))).scalar_one()
    course = Course(id=uuid.uuid4(), discipline_id=discipline.id, name=match, **create)
    db.add(course)
    await db.flush()
    print(f"  + создан курс «{match}»")
    return course


async def attempts_by_test(db, course_id) -> dict:
    rows = await db.execute(
        select(TestAttempt.test_id, func.count()).join(Test, Test.id == TestAttempt.test_id)
        .where(Test.course_id == course_id).group_by(TestAttempt.test_id))
    return dict(rows.all())


async def load_tests(db, course: Course, spec: list, bundle: str, pass_score: int, apply: bool):
    existing = (await db.execute(select(Test).where(Test.course_id == course.id))).scalars().all()
    attempts = await attempts_by_test(db, course.id)
    keep = set()

    for order, variant in enumerate(spec):
        title = variant["title"]
        for rel in variant["files"]:
            path = os.path.join(bundle, rel)
            with open(path, "rb") as f:
                questions = await asyncio.to_thread(parse_test_file, os.path.basename(path), f.read())
            for w in validate_parsed(questions):
                print(f"    ! {os.path.basename(path)}: {w}")
            for lang, group in _split(questions, None).items():
                valid = [q for q in group if q.is_valid]
                target = next((t for t in existing if t.title == title and t.language == lang), None)
                label = f"«{title or 'тест'}» {LANGUAGES.get(lang or '', lang)}: {len(valid)} вопр."
                if target is not None:
                    keep.add(target.id)
                    if attempts.get(target.id):
                        print(f"    ! {label} — НЕ заменён: по тесту {attempts[target.id]} попыток")
                        continue
                if not apply:
                    print(f"    {'заменить' if target else 'создать'} {label}")
                    continue
                if target is None:
                    target = Test(id=uuid.uuid4(), course_id=course.id, title=title, language=lang,
                                  pass_score=pass_score, max_attempts=3, time_limit_minutes=0,
                                  show_correct_answers=True)
                    db.add(target)
                    existing.append(target)
                    keep.add(target.id)
                target.sort_order = order
                await db.flush()
                await replace_questions(db, target, valid)
                print(f"    ✓ {label}")

    for t in existing:
        if t.id in keep:
            continue
        label = f"«{t.title or 'тест'}» {t.language or 'язык не указан'}"
        if attempts.get(t.id):
            print(f"    ! лишний тест {label} оставлен: по нему {attempts[t.id]} попыток")
            continue
        print(f"    {'✓ удалён' if apply else 'удалить'} лишний тест {label}")
        if apply:
            await db.execute(delete(Test).where(Test.id == t.id))
            shutil.rmtree(_image_dir(t.id), ignore_errors=True)

    if apply:
        for t in existing:
            if t.id in keep:
                t.pass_score = pass_score
    print(f"    проходной балл всех тестов курса: {pass_score}%")


async def load_materials(db, course: Course, files: list, bundle: str, apply: bool, pool, pending):
    existing = {m.title: m for m in (await db.execute(
        select(CourseMaterial).where(CourseMaterial.course_id == course.id))).scalars()}
    folders = {f.name: f for f in (await db.execute(
        select(CourseMaterialFolder).where(CourseMaterialFolder.course_id == course.id))).scalars()}
    order = (await db.execute(select(func.coalesce(func.max(CourseMaterial.sort_order), 0))
                              .where(CourseMaterial.course_id == course.id))).scalar_one()
    added = skipped = filed = 0
    new_folders = []
    mat_dir = os.path.join(settings.STORAGE_LOCAL_PATH, "materials", str(course.id))

    async def folder_id(name):
        if not name:
            return None
        if name not in folders:
            new_folders.append(name)
            folders[name] = CourseMaterialFolder(id=uuid.uuid4(), course_id=course.id, name=name,
                                                 sort_order=len(folders) + 1)
            if apply:
                db.add(folders[name])
                await db.flush()  # раньше материалов: связи между моделями нет
        return folders[name].id

    for position, entry in enumerate(files, 1):
        rel, folder = (entry, None) if isinstance(entry, str) else (entry["path"], entry.get("folder"))
        src = os.path.join(bundle, rel)
        title = material_title(src)
        fid = await folder_id(folder)
        if title in existing:
            skipped += 1
            mat = existing[title]
            # Уже загруженный материал без папки — разложить (папки, заданные вручную, не трогаем).
            if fid and mat.folder_id is None:
                filed += 1
                if apply:
                    mat.folder_id = fid
                    mat.sort_order = position  # порядок из пакета (1, 2 … 10, а не 1, 10, 2)
            continue
        added += 1
        existing[title] = None
        if not apply:
            continue
        ext = os.path.splitext(src)[1].lower()
        os.makedirs(mat_dir, exist_ok=True)
        dst = os.path.join(mat_dir, f"{uuid.uuid4()}{ext}")
        shutil.copyfile(src, dst)
        order += 1
        mat = CourseMaterial(course_id=course.id, title=title,
                             material_type=MATERIAL_TYPES.get(ext, MaterialType.docx), folder_id=fid,
                             file_path=dst, file_size_bytes=os.path.getsize(dst), sort_order=order)
        db.add(mat)
        existing[title] = mat
        if ext in _OFFICE_EXTENSIONS:
            pending.append(pool.submit(_convert_to_pdf, dst))
    if apply:
        await db.flush()
    verb = "добавлено" if apply else "добавить"
    print(f"    материалы: {verb} {added}, уже есть {skipped}"
          + (f", разложить по папкам {filed}" if filed else ""))
    if new_folders:
        print(f"    папки: {'созданы' if apply else 'создать'} — {', '.join(new_folders)}")


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bundle")
    ap.add_argument("--apply", action="store_true", help="записать (без флага — только план)")
    ap.add_argument("--pass-score", type=int, default=70)
    ap.add_argument("--only", help="ключи курсов через запятую")
    ap.add_argument("--materials-only", action="store_true", help="тесты не трогать")
    ap.add_argument("--tests-only", action="store_true", help="материалы не трогать")
    ap.add_argument("--create-missing", action="store_true",
                    help="создать курсы, которых нет (для локальной проверки)")
    args = ap.parse_args()
    engine.echo = False  # в dev включён вывод SQL

    with open(os.path.join(args.bundle, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    only = set(args.only.split(",")) if args.only else None

    pool = ThreadPoolExecutor(max_workers=3)
    pending = []
    async with AsyncSessionLocal() as db:
        for key, spec in manifest.items():
            if only and key not in only:
                continue
            create = None
            if args.create_missing:
                create = {"staff_category": spec.get("staff_category")}
            course = await find_course(db, spec["match"], create)
            print(f"== {key}: «{course.name}»")
            if not args.materials_only:
                await load_tests(db, course, spec["tests"], args.bundle, args.pass_score, args.apply)
            if not args.tests_only:
                await load_materials(db, course, spec["materials"], args.bundle, args.apply, pool, pending)
        if args.apply:
            await db.commit()
            print("Записано в базу.")
        else:
            await db.rollback()
            print("План — ничего не записано. Для записи добавьте --apply.")
    if pending:
        print(f"Конвертация в PDF для просмотра: {len(pending)} файлов…")
        for i, fut in enumerate(pending, 1):
            fut.result()
            if i % 10 == 0:
                print(f"  {i}/{len(pending)}")
    pool.shutdown()
    print("Готово.")


if __name__ == "__main__":
    asyncio.run(main())

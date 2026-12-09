"""Загрузка вопросов теста из файлов методистов (.docx / .doc / .rtf).

Один файл может дать два теста: вопросы на казахском и русском идут в нём
вперемешку — они делятся по языку, и у курса появляется тест варианта
(title) на каждом языке. Вопросы без правильного ответа (или с несколькими)
не загружаются — они попадают в предупреждения, чтобы методист исправил файл.
"""
import os
import shutil
import subprocess
import tempfile
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.docx_parser import ParsedQuestion, parse_docx, split_by_language, validate_parsed
from app.models.test import LANGUAGES, Test, TestQuestion, TestQuestionOption

TEST_FILE_EXTENSIONS = {".docx", ".doc", ".rtf"}
WEB_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
DEFAULT_PASS_SCORE = 70
MIN_LANGUAGE_SHARE = 0.2  # меньше — считаем ошибкой распознавания языка


class ImportError_(ValueError):
    """Файл не удалось разобрать — сообщение для админа."""


# ─── LibreOffice ──────────────────────────────────────────────────────────────

def _libreoffice_convert(data: bytes, ext: str, target: str) -> bytes | None:
    """Перевести файл в другой формат (docx, png) через LibreOffice."""
    work = tempfile.mkdtemp(prefix="lo_conv_")
    profile = tempfile.mkdtemp(prefix="lo_profile_")
    try:
        src = os.path.join(work, "src" + ext)
        with open(src, "wb") as f:
            f.write(data)
        subprocess.run(
            ["libreoffice", "--headless", "--norestore",
             f"-env:UserInstallation=file://{profile}",
             "--convert-to", target, "--outdir", work, src],
            timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={**os.environ, "HOME": profile},
        )
        out = os.path.join(work, "src." + target)
        if os.path.exists(out):
            with open(out, "rb") as f:
                return f.read()
        return None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(profile, ignore_errors=True)


def to_docx(data: bytes, filename: str) -> bytes:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in TEST_FILE_EXTENSIONS:
        raise ImportError_("Тест загружается из Word: .docx, .doc или .rtf")
    if ext == ".docx":
        return data
    converted = _libreoffice_convert(data, ext, "docx")
    if not converted:
        raise ImportError_(f"Не удалось открыть файл {ext} — сохраните его в Word как .docx")
    return converted


def to_web_image(blob: bytes, ext: str) -> tuple[bytes, str] | None:
    """Картинка, которую покажет браузер: WMF/EMF/BMP из старых Word — в PNG."""
    ext = ext.lower()
    if ext in WEB_IMAGE_EXTENSIONS:
        return blob, ext
    png = _libreoffice_convert(blob, ext, "png")
    return (png, ".png") if png else None


def parse_test_file(filename: str, data: bytes) -> list[ParsedQuestion]:
    """Синхронно (LibreOffice, разбор) — вызывать через run_in_threadpool."""
    try:
        questions = parse_docx(to_docx(data, filename))
    except ImportError_:
        raise
    except Exception as e:  # битый файл
        raise ImportError_(f"Ошибка разбора файла: {e}") from e
    for q in questions:
        if q.image:
            q.image = to_web_image(*q.image)
    return questions


# ─── Запись в базу ────────────────────────────────────────────────────────────

def _image_dir(test_id) -> str:
    return os.path.join(settings.STORAGE_LOCAL_PATH, "question_images", str(test_id))


async def replace_questions(db: AsyncSession, test: Test, questions: list[ParsedQuestion]) -> None:
    """Заменить вопросы теста; настройки теста (порог, попытки) остаются."""
    old_ids = (await db.execute(
        select(TestQuestion.id).where(TestQuestion.test_id == test.id)
    )).scalars().all()
    if old_ids:
        await db.execute(delete(TestQuestionOption).where(TestQuestionOption.question_id.in_(old_ids)))
        await db.execute(delete(TestQuestion).where(TestQuestion.test_id == test.id))
    shutil.rmtree(_image_dir(test.id), ignore_errors=True)

    for order, pq in enumerate(questions, 1):
        image_path = None
        if pq.image:
            os.makedirs(_image_dir(test.id), exist_ok=True)
            image_path = os.path.join(_image_dir(test.id), f"{uuid.uuid4()}{pq.image[1]}")
            with open(image_path, "wb") as f:
                f.write(pq.image[0])
        q = TestQuestion(id=uuid.uuid4(), test_id=test.id, text=pq.text,
                         image_path=image_path, sort_order=order)
        db.add(q)
        for i, po in enumerate(pq.options, 1):
            db.add(TestQuestionOption(id=uuid.uuid4(), question_id=q.id,
                                      text=po.text, is_correct=po.is_correct, sort_order=i))
    await db.flush()


def _split(questions: list[ParsedQuestion], only_language: str | None) -> dict[str | None, list[ParsedQuestion]]:
    by_lang = split_by_language(questions)
    if len(by_lang) > 1:
        # Файл на одном языке, где пара вопросов распозналась как другой
        # (термины, имена) — не плодить из них отдельный тест.
        main = max(by_lang, key=lambda k: len(by_lang[k]))
        if all(len(g) < len(questions) * MIN_LANGUAGE_SHARE for k, g in by_lang.items() if k != main):
            by_lang = {main: questions}
    if only_language:
        # Двуязычный файл в тест одного языка — берём только его половину.
        return {only_language: by_lang.get(only_language) or questions}
    return by_lang


async def import_file(
    db: AsyncSession,
    course_id,
    questions: list[ParsedQuestion],
    title: str | None = None,
    test: Test | None = None,
) -> dict:
    """Загрузить разобранный файл в курс.

    test задан — заменить вопросы этого теста (из файла берётся язык теста,
    если он указан). Иначе — тест варианта title на каждом языке файла:
    есть — вопросы заменяются, нет — создаётся."""
    warnings = validate_parsed(questions)
    if not questions:
        raise ImportError_(warnings[0] if warnings else "Файл пуст")

    groups = _split(questions, test.language if test else None)
    existing = [] if test else (await db.execute(
        select(Test).where(Test.course_id == course_id)
    )).scalars().all()
    pass_score = existing[0].pass_score if existing else DEFAULT_PASS_SCORE
    title = (title or "").strip() or None

    result = []
    for lang, group in groups.items():
        valid = [q for q in group if q.is_valid]
        target = test or next(
            (t for t in existing if (t.title or None) == title and t.language == lang), None)
        if target is None:
            target = Test(
                id=uuid.uuid4(), course_id=course_id, title=title, language=lang,
                pass_score=pass_score, max_attempts=3, time_limit_minutes=0,
                show_correct_answers=True, sort_order=len(existing),
            )
            db.add(target)
            await db.flush()
            existing.append(target)
        await replace_questions(db, target, valid)
        result.append({
            "test_id": str(target.id), "title": target.title, "language": target.language,
            "language_name": LANGUAGES.get(target.language or ""), "imported": len(valid),
            "skipped": len(group) - len(valid),
        })
    return {"tests": result, "imported": sum(r["imported"] for r in result), "warnings": warnings}

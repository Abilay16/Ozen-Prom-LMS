"""
Несколько тестов у курса: варианты и языки.

Файлы методистов КУЦ: номера и буквы — автонумерация Word, вопрос жирный,
правильный ответ отмечен * в конце варианта, казахский и русский вопросы идут
вперемешку. Из такого файла получаются два теста варианта — қазақша и
русский, и слушатель выбирает вариант и язык перед тестом.
"""
import io
import os
import struct
import zlib
from uuid import uuid4

from docx import Document
from sqlalchemy import select

from app.core.config import settings
from app.core.docx_parser import parse_docx, split_by_language
from app.core.security import create_access_token, hash_password
from app.models.assignment import AssignmentStatus, UserCourseAssignment
from app.models.course import Course
from app.models.discipline import Discipline
from app.models.test import Test
from app.models.user import User
from tests.conftest import make_admin

def _png() -> bytes:
    """Настоящая PNG 1×1 — python-docx проверяет картинку при вставке."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    return (bytes([137, 80, 78, 71, 13, 10, 26, 10])
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, 255, 0, 0])))
            + chunk(b"IEND", b""))


PNG = _png()


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def _docx(blocks, image_for=None) -> bytes:
    """blocks: [(вопрос, [варианты])]; правильный вариант — с * в конце."""
    doc = Document()
    doc.add_paragraph("ТЕСТОВЫЕ ВОПРОСЫ").runs[0].bold = True
    for i, (question, options) in enumerate(blocks):
        doc.add_paragraph().add_run(question).bold = True
        if image_for == i:
            path = os.path.join(os.path.dirname(__file__), "_tmp_img.png")
            with open(path, "wb") as f:
                f.write(PNG)
            doc.add_picture(path)
            os.remove(path)
        for opt in options:
            doc.add_paragraph(opt, style="List Number")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


BILINGUAL = [
    ("Өрт сөндіргішті қалай қолдану керек?", ["Пломбаны алып, өртке бағыттау *", "Шелекпен құю", "Күту"]),
    ("Как применять огнетушитель?", ["Сорвать пломбу и направить на огонь *", "Залить из ведра", "Ждать"]),
    ("Қандай жұмыстар өрт қауіпті?", ["Дәнекерлеу жұмыстары *", "Кеңсе жұмысы", "Демалыс"]),
    ("Какие работы пожароопасны?", ["Сварочные работы *", "Офисная работа", "Отдых"]),
]


def test_parser_word_lists_with_star_and_languages():
    questions = parse_docx(_docx(BILINGUAL))
    assert len(questions) == 4
    assert all(q.is_valid for q in questions)
    assert questions[1].text == "Как применять огнетушитель?"
    assert [o.text for o in questions[1].options][0] == "Сорвать пломбу и направить на огонь"
    by_lang = split_by_language(questions)
    assert len(by_lang["kk"]) == 2 and len(by_lang["ru"]) == 2


def test_parser_russian_question_with_kazakh_term_stays_russian():
    q = parse_docx(_docx([("Чем подогревают вязкую (қоймалжың) нефть в резервуарах?",
                           ["Паровыми змеевиками *", "Открытым огнём"])]))[0]
    assert q.language == "ru"


def test_parser_shift_enter_block_and_image():
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("Что означает знак в плане эвакуации?").bold = True
    p.add_run("\n1) Запасной путь\n2) Основной путь *\n3) Запретный путь")
    buf = io.BytesIO()
    doc.save(buf)
    q = parse_docx(buf.getvalue())[0]
    assert [o.is_correct for o in q.options] == [False, True, False]

    q = parse_docx(_docx([BILINGUAL[1]], image_for=0))[0]
    assert q.image and q.image[1] == ".png" and q.is_valid


async def _course(db):
    disc = Discipline(id=uuid4(), code=f"D{uuid4().hex[:5]}", name="ПТМ")
    course = Course(id=uuid4(), discipline_id=disc.id, name="ПТМ Рабочие")
    db.add_all([disc, course])
    await db.flush()
    return course


async def test_import_splits_languages_and_replaces(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    _, token = await make_admin(db, is_superadmin=True)
    course = await _course(db)
    await db.commit()

    broken = BILINGUAL + [("Вопрос без отметки?", ["Да", "Нет"])]
    resp = await http.post(
        f"/api/v1/admin/courses/{course.id}/tests/import", headers=auth(token),
        data={"title": "Для рабочих"},
        files={"file": ("ptm.docx", _docx(broken, image_for=1), "application/octet-stream")},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    by_lang = {t["language"]: t for t in body["tests"]}
    assert by_lang["kk"]["imported"] == 2
    assert by_lang["ru"]["imported"] == 2 and by_lang["ru"]["skipped"] == 1
    assert any("не отмечен" in w for w in body["warnings"])

    tests = (await http.get(f"/api/v1/admin/courses/{course.id}/tests", headers=auth(token))).json()
    assert {(t["title"], t["language"], t["question_count"]) for t in tests} == {
        ("Для рабочих", "kk", 2), ("Для рабочих", "ru", 2)}
    assert all(t["pass_score"] == 70 for t in tests)

    ru = next(t for t in tests if t["language"] == "ru")
    full = (await http.get(f"/api/v1/admin/tests/{ru['id']}", headers=auth(token))).json()
    image_url = full["questions"][0]["image_url"]
    assert image_url
    img = await http.get(image_url)
    assert img.status_code == 200 and img.content == PNG

    # Повторная загрузка того же варианта заменяет вопросы, тестов не прибавляется.
    resp = await http.post(
        f"/api/v1/admin/courses/{course.id}/tests/import", headers=auth(token),
        data={"title": "Для рабочих"},
        files={"file": ("ptm.docx", _docx(BILINGUAL[:2]), "application/octet-stream")},
    )
    assert resp.status_code == 201, resp.text
    tests = (await http.get(f"/api/v1/admin/courses/{course.id}/tests", headers=auth(token))).json()
    assert sorted(t["question_count"] for t in tests) == [1, 1]
    # Старая картинка удалена вместе со старыми вопросами.
    assert not os.path.exists(os.path.join(tmp_path, "question_images", ru["id"]))


async def test_learner_picks_variant_and_language(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    _, admin_token = await make_admin(db, is_superadmin=True)
    course = await _course(db)
    user = User(id=uuid4(), login=f"l_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                full_name="Слушатель", normalized_full_name="слушатель", is_active=True)
    db.add(user)
    await db.flush()
    assignment = UserCourseAssignment(id=uuid4(), user_id=user.id, course_id=course.id,
                                      discipline_id=course.discipline_id, status=AssignmentStatus.assigned)
    db.add(assignment)
    await db.commit()
    for title in ("Для рабочих", "Электрогазосварка"):
        resp = await http.post(
            f"/api/v1/admin/courses/{course.id}/tests/import", headers=auth(admin_token),
            data={"title": title},
            files={"file": ("t.docx", _docx(BILINGUAL), "application/octet-stream")},
        )
        assert resp.status_code == 201, resp.text
    # Пустой тест слушателю не показывается.
    await http.post(f"/api/v1/admin/tests/courses/{course.id}", headers=auth(admin_token),
                    json={"title": "Пустой"})

    token = create_access_token(str(user.id), {"role": "learner"})
    detail = (await http.get(f"/api/v1/learner/me/courses/{assignment.id}", headers=auth(token))).json()
    assert len(detail["tests"]) == 4
    assert {t["title"] for t in detail["tests"]} == {"Для рабочих", "Электрогазосварка"}

    resp = await http.post(f"/api/v1/learner/me/courses/{assignment.id}/start-test", headers=auth(token))
    assert resp.status_code == 422  # тестов несколько — надо выбрать

    # Чужой тест не выбрать.
    other = await _course(db)
    await db.commit()
    resp = await http.post(f"/api/v1/admin/tests/courses/{other.id}", headers=auth(admin_token), json={})
    resp = await http.post(f"/api/v1/learner/me/courses/{assignment.id}/start-test",
                           headers=auth(token), json={"test_id": resp.json()["id"]})
    assert resp.status_code == 404

    pick = next(t for t in detail["tests"] if t["title"] == "Электрогазосварка" and t["language"] == "kk")
    resp = await http.post(f"/api/v1/learner/me/courses/{assignment.id}/start-test",
                           headers=auth(token), json={"test_id": pick["id"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["test_id"] == pick["id"] and data["total_questions"] == 2
    assert "is_correct" not in resp.text
    assert all("Өрт" in q["text"] or "Қандай" in q["text"] for q in data["questions"])



async def test_delete_test_with_attempts_refused(http, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", str(tmp_path))
    _, admin_token = await make_admin(db, is_superadmin=True)
    course = await _course(db)
    user = User(id=uuid4(), login=f"l_{uuid4().hex[:6]}", password_hash=hash_password("x"),
                full_name="Слушатель", normalized_full_name="слушатель", is_active=True)
    db.add(user)
    await db.flush()
    assignment = UserCourseAssignment(id=uuid4(), user_id=user.id, course_id=course.id,
                                      discipline_id=course.discipline_id, status=AssignmentStatus.assigned)
    db.add(assignment)
    await db.commit()
    await http.post(f"/api/v1/admin/courses/{course.id}/tests/import", headers=auth(admin_token),
                    files={"file": ("t.docx", _docx(BILINGUAL[1::2]), "application/octet-stream")})
    test = (await db.execute(select(Test).where(Test.course_id == course.id))).scalar_one()
    token = create_access_token(str(user.id), {"role": "learner"})
    resp = await http.post(f"/api/v1/learner/me/courses/{assignment.id}/start-test", headers=auth(token))
    assert resp.status_code == 200, resp.text  # один тест — выбирать нечего

    resp = await http.delete(f"/api/v1/admin/tests/{test.id}", headers=auth(admin_token))
    assert resp.status_code == 409


def test_split_keeps_single_language_file_whole():
    """Пара вопросов, распознанных как другой язык, не становится отдельным тестом."""
    from app.core.docx_parser import ParsedOption, ParsedQuestion
    from app.services.tests.importer import _split

    def q(text):
        return ParsedQuestion(text, [ParsedOption("а", True), ParsedOption("б", False)])
    ru = [q(f"Какой порядок действий при пожаре номер {i}?") for i in range(9)]
    kk = [q("Өрт кезінде қандай әрекет жасалады?")]
    assert list(_split(ru + kk, None)) == ["ru"]
    assert len(_split(ru + kk, None)["ru"]) == 10
    # Двуязычный файл делится пополам; в тест одного языка — только его часть.
    both = ru + kk * 9
    assert sorted(_split(both, None)) == ["kk", "ru"]
    assert len(_split(both, "kk")["kk"]) == 9

"""Критерии экзамена ӨМГ («тест критериий.xlsx»): время, число вопросов,
зачёт, 1 попытка; ГО — бессрочное удостоверение.

    python scripts/apply_exam_criteria.py            # показать, что изменится
    python scripts/apply_exam_criteria.py --apply    # записать
"""
import argparse
import asyncio

from sqlalchemy import select

import app.models  # noqa: F401
from app.core.database import AsyncSessionLocal, engine
from app.models.course import Course
from app.models.test import Test
from app.models.training_type import TrainingType

# Курс → (минут, вопросов на экзамене, зачёт «столько из»).
CRITERIA = {
    "ПромБез Рабочие": (60, 60, 42),
    "ПромБез ИТР": (120, 100, 70),
    "БиОТ ИТР": (60, 80, 64),
    "ПТМ Рабочие": (90, 60, 42),
    "ПТМ ИТР": (90, 60, 42),
    "Гражданская оборона(ГО)": (120, 100, 70),
}
ATTEMPTS = 1
# Срок удостоверения по виду обучения, лет; 0 — бессрочно.
# БиОТ и ПромБез: ИТР 3 года / рабочие 1 год — задаётся категорией протокола.
VALIDITY = {"ptm": 3, "go": 0}


async def main(apply: bool):
    engine.echo = False
    async with AsyncSessionLocal() as db:
        courses = {c.name: c for c in (await db.execute(select(Course))).scalars().all()}
        for name, (minutes, count, need) in CRITERIA.items():
            course = courses.get(name)
            if not course:
                print(f"!! курс не найден: {name}")
                continue
            score = round(need * 100 / count)
            tests = (await db.execute(select(Test).where(Test.course_id == course.id))).scalars().all()
            for t in tests:
                old = (t.time_limit_minutes, t.exam_question_count, t.pass_score, t.max_attempts)
                new = (minutes, count, score, ATTEMPTS)
                mark = "=" if old == new else "→"
                print(f"{name} | {t.title or '—'} {t.language or ''}: "
                      f"мин/вопр/порог/попыток {old} {mark} {new}")
                t.time_limit_minutes, t.exam_question_count, t.pass_score, t.max_attempts = new
        for code, years in VALIDITY.items():
            tt = (await db.execute(select(TrainingType).where(TrainingType.code == code))).scalar_one_or_none()
            if tt:
                print(f"срок {code}: {tt.validity_years} → {years or 'бессрочно'}")
                tt.validity_years = years
        if apply:
            await db.commit()
            print("Записано.")
        else:
            await db.rollback()
            print("Пробный прогон — ничего не записано (добавьте --apply).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    asyncio.run(main(ap.parse_args().apply))

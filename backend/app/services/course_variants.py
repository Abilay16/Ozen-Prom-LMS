"""Курсы внутри вида обучения со своим бланком.

ГПМ (грузоподъёмные механизмы) — курс под ПромБез: протокол и удостоверение
по бланку ПромБез, но в протоколе только Правила для ГПМ, а в удостоверении
курс «ГПМ (Грузоподъемные механизмы)» и номер ГПМ-…

Курс узнаётся по дисциплине, выбранной в протоколе, и запоминается в
протоколе и удостоверении (course_variant) — переименование дисциплины
выданные документы не меняет.
"""
import re

VARIANTS = {
    "gpm": {"name": "ГПМ (Грузоподъемные механизмы)", "short": "ГПМ", "parent": "prombez"},
}

_GPM = re.compile(r"гпм|грузоподъ", re.IGNORECASE)


def variant_for(discipline, training_type_code: str | None) -> str | None:
    """Курс-вариант протокола по его дисциплине и виду обучения."""
    if discipline is None:
        return None
    text = f"{discipline.name or ''} {discipline.code or ''}"
    if _GPM.search(text) and training_type_code == VARIANTS["gpm"]["parent"]:
        return "gpm"
    return None


def course_name(variant: str | None) -> str | None:
    return VARIANTS[variant]["name"] if variant in VARIANTS else None


def course_short(variant: str | None) -> str | None:
    return VARIANTS[variant]["short"] if variant in VARIANTS else None

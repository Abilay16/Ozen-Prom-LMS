"""ФИО из ASBR: чистка и ключ для сравнения."""
import re

# Латинские буквы, неотличимые на вид от кириллических. В ASBR встречаются
# («Cариев» с латинской C) — с ними человек не находится поиском и не
# узнаётся при переводе.
_LAT2CYR = str.maketrans({
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М",
    "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у", "k": "к",
})
_CYR = re.compile(r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]")


def clean_full_name(raw: str | None) -> str:
    s = " ".join((raw or "").split())
    if _CYR.search(s):
        s = s.translate(_LAT2CYR)
    return s


def name_key(raw: str | None) -> str:
    """Ключ сравнения: регистр, ё/е, пробелы и латиница-двойник не важны."""
    return clean_full_name(raw).lower().replace("ё", "е")


def clean_text(raw: str | None, limit: int = 255) -> str | None:
    s = " ".join((raw or "").split())
    return s[:limit] or None


def clean_number(raw) -> str | None:
    s = "".join(str(raw or "").split())
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s[:32] or None

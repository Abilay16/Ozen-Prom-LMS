"""
Парсер Word-файлов с тестовыми вопросами.

Файлы методистов бывают двух видов, парсер пробует оба разбора и берёт тот,
где больше вопросов с ровно одним правильным ответом.

1. Буквы в тексте:
       1. Вопрос
       А) вариант          — правильный: *А) / А)* / А) *текст / А) текст* /
       *Б) вариант           жирный вариант
2. Списки Word (номера и буквы — автонумерация, в тексте их нет):
       Вопрос              — жирный, или отдельный пункт списка
       вариант                за ним 2–6 вариантов, правильный
       вариант *              отмечен * в любом месте строки

Вопросы на казахском и русском могут идти вперемешку (казахский, потом тот
же вопрос по-русски) — язык каждого вопроса определяется по буквам
(language), а split_by_language делит их на два теста.
Пустые строки, титульный лист и «Дұрыс жауап:» пропускаются.
"""

import io
import re
from dataclasses import dataclass, field


@dataclass
class ParsedOption:
    text: str
    is_correct: bool


@dataclass
class ParsedQuestion:
    text: str
    options: list[ParsedOption] = field(default_factory=list)
    # Картинка к вопросу (знак, схема): (байты, расширение вроде ".png").
    image: tuple[bytes, str] | None = None

    @property
    def language(self) -> str:
        return detect_language(self.text + " " + " ".join(o.text for o in self.options))

    @property
    def is_valid(self) -> bool:
        return len(self.options) >= 2 and sum(o.is_correct for o in self.options) == 1


# ─── Язык ─────────────────────────────────────────────────────────────────────

_KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")


def detect_language(text: str) -> str:
    """'kk' если казахских букв заметная доля, иначе 'ru'.

    Одна-две казахские буквы в русском вопросе бывают — термин в скобках
    вроде «вязкую (қоймалжың) нефть», поэтому считаем долю, а не наличие."""
    cyr = sum(1 for ch in text if 'а' <= ch.lower() <= 'я' or ch in _KK_LETTERS)
    kk = sum(1 for ch in text if ch in _KK_LETTERS)
    return "kk" if cyr and kk / cyr >= 0.03 else "ru"


def split_by_language(questions: list[ParsedQuestion]) -> dict[str, list[ParsedQuestion]]:
    out: dict[str, list[ParsedQuestion]] = {}
    for q in questions:
        out.setdefault(q.language, []).append(q)
    return out


# ─── Разбор 1: буквы и номера в тексте ───────────────────────────────────────

_Q_RE = re.compile(r'^\s*\d+[.)]\s+(.+)', re.DOTALL)
_LETTERS = r'[АБВГДЕЖЗИКABCDEFGHabcdefghабвгдежзик]'
_OPT_RE = re.compile(
    r'^\s*(?P<star1>\*)?(?P<letter>' + _LETTERS + r')[).]\s*(?P<star2>\*)?(?P<text>.+)',
    re.DOTALL,
)
_SKIP_RE = re.compile(r'^(Дұрыс жауап|Правильный ответ|Correct answer)\s*:', re.IGNORECASE)


def _first_run_bold(para) -> bool:
    runs = [r for r in para.runs if r.text.strip()]
    return bool(runs and runs[0].bold)


def _parse_lettered(paragraphs) -> list[ParsedQuestion]:
    questions: list[ParsedQuestion] = []
    current: ParsedQuestion | None = None
    for para in paragraphs:
        for line in (ln.strip() for ln in para.text.split('\n')):
            if not line or _SKIP_RE.match(line):
                continue
            q_match = _Q_RE.match(line)
            opt_match = _OPT_RE.match(line)
            if q_match and not opt_match:
                if current is not None:
                    questions.append(current)
                current = ParsedQuestion(text=q_match.group(1).strip())
            elif opt_match and current is not None:
                text = opt_match.group('text').strip()
                star = bool(opt_match.group('star1') or opt_match.group('star2'))
                if text.startswith('*'):
                    text, star = text[1:].strip(), True
                if text.endswith('*'):
                    text, star = text[:-1].strip(), True
                current.options.append(ParsedOption(text=text, is_correct=star or _first_run_bold(para)))
    if current is not None:
        questions.append(current)
    return questions


# ─── Разбор 2: списки Word, правильный ответ со * ─────────────────────────────

_NUM_PREFIX = re.compile(r'^\s*\d{1,3}\s*[.)]\s*')
_OPT_PREFIX = re.compile(r'^\s*(?:\d|[А-ДA-Eа-дa-e])\s*[.)]\s+')


def _list_key(para):
    """Номер списка Word, к которому принадлежит абзац (None — не в списке)."""
    ppr = para._p.pPr
    if ppr is None or ppr.numPr is None or ppr.numPr.numId is None:
        return None
    ilvl = ppr.numPr.ilvl.val if ppr.numPr.ilvl is not None else 0
    return (ppr.numPr.numId.val, ilvl)


def _clean_question(text: str) -> str:
    return _NUM_PREFIX.sub('', text, count=1).strip()


def _clean_option(text: str) -> tuple[str, bool]:
    correct = '*' in text
    text = _OPT_PREFIX.sub('', text.replace('*', ''), count=1)
    return re.sub(r'\s+', ' ', text).strip().rstrip(';').strip(), correct


_CAPTION = re.compile(r'^\(.{1,40}\)$')


# «1)» / «А)» в начале строки — это вариант, даже если он жирный.
_OPT_START = re.compile(r'^\s*(?:[1-6]|[А-ДA-Eа-дa-e])\)')


def _is_question_bold(para, text: str) -> bool:
    return '*' not in text and not _OPT_START.match(text) and _first_run_bold(para)


def _images(para) -> list[tuple[bytes, str]]:
    """Картинки абзаца: DrawingML (a:blip) и старые VML (v:imagedata)."""
    from docx.oxml.ns import qn
    rids = [b.get(qn('r:embed')) for b in para._p.iter(qn('a:blip'))]
    rids += [v.get(qn('r:id')) for v in para._p.iter('{urn:schemas-microsoft-com:vml}imagedata')]
    out = []
    for rid in filter(None, rids):
        part = para.part.related_parts.get(rid)
        if part is not None and getattr(part, 'blob', None):
            ext = '.' + part.partname.split('.')[-1].lower()
            out.append((part.blob, ext))
    return out


def _question_flags_by_list(paras) -> list[bool]:
    """Вопрос — абзац из другого списка, чем идущие за ним варианты."""
    keys = [_list_key(p) for p, _ in paras]
    flags = []
    for i, (_, text) in enumerate(paras):
        nxt = keys[i + 1] if i + 1 < len(keys) else None
        nxt2 = keys[i + 2] if i + 2 < len(keys) else None
        flags.append(
            '*' not in text and nxt is not None and keys[i] != nxt and nxt == nxt2
        )
    return flags


def _assemble(paras, flags) -> list[ParsedQuestion]:
    """paras — (абзац, строка); строка None — абзац только с картинкой.

    Картинка между текстом вопроса и первым вариантом — к этому вопросу,
    после вариантов — к следующему (её ставят над вопросом)."""
    questions: list[ParsedQuestion] = []
    current: ParsedQuestion | None = None
    pending: tuple[bytes, str] | None = None
    for (para, text), is_q in zip(paras, flags):
        if text is None:
            imgs = _images(para)
            if current is not None and not current.options and current.image is None:
                current.image = imgs[0]
            elif imgs:
                pending = imgs[0]
            continue
        if is_q:
            if current is not None:
                questions.append(current)
            current = ParsedQuestion(text=_clean_question(text), image=pending)
            pending = None
        elif current is not None:
            opt, correct = _clean_option(text)
            # «(зеленый)» сразу под вопросом — пояснение к знаку, не вариант.
            if not current.options and not correct and _CAPTION.match(opt):
                current.text = f"{current.text} {opt}"
            elif opt:
                current.options.append(ParsedOption(text=opt, is_correct=correct))
    if current is not None:
        questions.append(current)
    # Титульный лист и заголовки дают «вопросы» без вариантов — выбрасываем,
    # как и обрывки до первого настоящего вопроса.
    questions = [q for q in questions if q.options]
    while questions and len(questions[0].options) < 2:
        questions.pop(0)
    return questions


def _parse_structural(paragraphs, how: str) -> list[ParsedQuestion]:
    # Абзац с Shift+Enter («Вопрос\n1) вариант\n2) вариант*») — строки после
    # первой всегда варианты; первая строка решается как обычный абзац.
    paras, tails, image_after = [], [], []
    for p in paragraphs:
        lines = [re.sub(r'\s+', ' ', ln).strip() for ln in p.text.split('\n')]
        lines = [ln for ln in lines if ln and not _SKIP_RE.match(ln)]
        for i, ln in enumerate(lines):
            paras.append((p, ln))
            tails.append(i > 0)
            image_after.append(False)
        if _images(p):
            if paras and paras[-1][0] is p:
                image_after[-1] = True
            else:  # абзац только с картинкой
                paras.append((p, None))
                tails.append(True)
                image_after.append(False)
    text_idx = [i for i, (_, t) in enumerate(paras) if t is not None]
    text_paras = [paras[i] for i in text_idx]
    if how == "bold":
        text_flags = [_is_question_bold(p, t) for p, t in text_paras]
    elif how == "list":
        text_flags = _question_flags_by_list(text_paras)
    else:  # жирный или отдельный список
        text_flags = [a or b for a, b in zip(
            [_is_question_bold(p, t) for p, t in text_paras], _question_flags_by_list(text_paras))]
    flags = [False] * len(paras)
    for i, f in zip(text_idx, text_flags):
        flags[i] = f and not tails[i]
    # Картинка в одном абзаце с текстом — отдельной записью сразу после него.
    items, item_flags = [], []
    for item, f, img in zip(paras, flags, image_after):
        items.append(item)
        item_flags.append(f)
        if img:
            items.append((item[0], None))
            item_flags.append(False)
    return _assemble(items, item_flags)


# ─── Выбор лучшего разбора ────────────────────────────────────────────────────

def _score(questions: list[ParsedQuestion]) -> tuple[int, int]:
    return (sum(q.is_valid for q in questions), -len(questions))


def parse_docx(file_bytes: bytes) -> list[ParsedQuestion]:
    """Принимает байты .docx файла, возвращает список вопросов."""
    from docx import Document

    paragraphs = Document(io.BytesIO(file_bytes)).paragraphs
    candidates = [
        _parse_lettered(paragraphs),
        _parse_structural(paragraphs, "bold"),
        _parse_structural(paragraphs, "list"),
        _parse_structural(paragraphs, "either"),
    ]
    return max(candidates, key=_score)


def validate_parsed(questions: list[ParsedQuestion]) -> list[str]:
    """Предупреждения по вопросам: нет вариантов, нет или несколько правильных."""
    warnings: list[str] = []
    if not questions:
        warnings.append("Не найдено ни одного вопроса. Проверьте формат файла.")
        return warnings

    for i, q in enumerate(questions, 1):
        head = q.text[:70] + ("…" if len(q.text) > 70 else "")
        n_correct = sum(o.is_correct for o in q.options)
        if len(q.options) < 2:
            warnings.append(f"Вопрос {i} «{head}»: меньше двух вариантов ответа.")
        elif n_correct == 0:
            warnings.append(f"Вопрос {i} «{head}»: не отмечен правильный ответ (*).")
        elif n_correct > 1:
            warnings.append(f"Вопрос {i} «{head}»: отмечено {n_correct} правильных ответа.")

    return warnings

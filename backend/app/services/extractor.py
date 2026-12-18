"""Rule-based извлечение условий из полиса (демо-фолбэк вместо GigaChat).

Слайд кейса: «Полис PDF → извлечение условий → перевод на человеческий».
Baseline: Python + pypdf + правила; LLM подключается в services/llm.py.
"""
import re
from typing import Dict, List, Tuple

from app.services.translator import COVERAGE_TITLES, translate_exclusion

EXCLUSION_MARKERS = [
    "не покр",
    "не является страховым случаем",
    "исключа",
    "не возмещ",
    "не распространяется",
    "не признаётся страховым случаем",
    "отказать в выплате",
    "не застрахован",
]

COVERAGE_MARKERS = [
    "покрыва",
    "страховым случаем признаётся",
    "возмеща",
    "выплата производитс",
]

# category -> ключевые слова. Специфичные категории идут первыми: для
# исключений берём первую совпавшую (алкоголь важнее «повреждения»),
# для покрытий собираем все совпавшие.
CATEGORY_RULES: List[Tuple[str, List[str]]] = [
    ("alcohol", ["алкогол", "опьянен"]),
    ("offroad", ["гонк", "соревнован", "трек", "бездорож"]),
    ("unofficial_repair", ["неофициальн", "самостоятельн ремонт"]),
    ("terror", ["теракт", "военн"]),
    ("tow", ["эвакуац", "буксиров"]),
    ("assistance", ["ассистан", "помощь на дорог"]),
    ("glass", ["стекл", "фар", "люк", "зеркал"]),
    ("damage", ["дтп", "столкновени", "повреждени", "удар"]),
    ("theft", ["угон", "хищени"]),
    ("nature", ["стихийн", "град", "наводнени", "ураган", "пожар"]),
    # --- ДМС: профиль застрахованного (медицина, не авто) ---
    ("preexisting", ["хроническ", "предсуществующ", "врожденн"]),
    ("outpatient", ["амбулатор", "поликлиник", "консультаци", "прием врача", "приём врача"]),
    ("inpatient", ["стационар", "госпитализац", "оперативн", "хирургическ"]),
    ("emergency", ["скорая помощь", "скорой помощи", "неотложн"]),
    ("diagnostics", ["лабораторн", "диагностик", "мрт", "кт ", "узи", "анализ"]),
    ("dental", ["стоматолог", "зубн", "ортодонт"]),
    ("home_visit", ["вызов врача", "врача на дом", "на дому"]),
    ("prophylaxis", ["чекап", "диспансеризац", "прививк", "профилактик"]),
    ("optics", ["офтальмолог", "зрени", "подбор очков"]),
    # --- ОСАГО: ответственность перед третьими лицами ---
    ("third_party_liability", ["ответственност", "третьих лиц", "вред жизни", "вред имуществ"]),
    ("europe_protocol", ["европротокол", "без участия полиции", "извещение"]),
]

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_HYPHEN_WRAP = re.compile(r"([а-яёa-z])-\s*\n\s*([а-яёa-z])", re.IGNORECASE)
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_LIST_ITEM_START = re.compile(r"^(?:\d+(?:\.\d+)*[.)]|[-•–—*]|[а-яa-z]\))\s+", re.IGNORECASE)
_CLAUSE_END = (".", "!", "?", ";", ":")


def _is_heading_line(line: str) -> bool:
    letters = [ch for ch in line if ch.isalpha()]
    return bool(letters) and all(ch.isupper() for ch in letters)


def normalize_policy_text(text: str) -> str:
    """Нормализует артефакты pypdf: мягкие переносы, разорванные дефисом слова и строки внутри абзаца."""
    cleaned = (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\u00ad", "")
        .replace("\u00a0", " ")
    )
    cleaned = _HYPHEN_WRAP.sub(
        lambda m: (
            f"{m.group(1)}{m.group(2)}"
            if m.group(2).islower()
            else f"{m.group(1)}-{m.group(2)}"
        ),
        cleaned,
    )

    merged_lines: List[str] = []
    for raw_line in cleaned.split("\n"):
        line = _MULTI_SPACE.sub(" ", raw_line).strip()
        if not line:
            if merged_lines and merged_lines[-1] != "":
                merged_lines.append("")
            continue

        if (
            merged_lines
            and merged_lines[-1] != ""
            and not merged_lines[-1].endswith(_CLAUSE_END)
            and not _is_heading_line(merged_lines[-1])
            and not _is_heading_line(line)
            and not _LIST_ITEM_START.match(line)
        ):
            merged_lines[-1] = f"{merged_lines[-1]} {line}"
        else:
            merged_lines.append(line)

    while merged_lines and merged_lines[-1] == "":
        merged_lines.pop()
    return "\n".join(merged_lines)


def _find_category(sentence_low: str) -> str:
    for category, keywords in CATEGORY_RULES:
        for kw in keywords:
            if kw in sentence_low:
                return category
    return "other"


def split_sentences(text: str) -> List[str]:
    """Сначала нормализуем переносы PDF и делим по строкам, затем по предложениям."""
    normalized = normalize_policy_text(text)
    parts: List[str] = []
    for line in normalized.splitlines():
        line = line.strip()
        if not line:
            continue
        parts.extend(s.strip() for s in _SENTENCE_SPLIT.split(line) if s.strip())
    return parts


def extract_coverage(text: str) -> List[Dict]:
    found: Dict[str, str] = {}
    for sentence in split_sentences(text):
        low = sentence.lower()
        # «не покрывает» содержит «покрывает» — исключения не считаем покрытием
        if not any(marker in low for marker in COVERAGE_MARKERS):
            continue
        if any(marker in low for marker in EXCLUSION_MARKERS):
            continue
        for category, keywords in CATEGORY_RULES:
            if category in found:
                continue
            if any(kw in low for kw in keywords):
                found[category] = sentence
    return [
        {"category": c, "title": COVERAGE_TITLES.get(c, c)}
        for c, sentence in found.items()
    ]


def extract_exclusions(text: str) -> List[Dict]:
    exclusions: List[Dict] = []
    seen_originals = set()
    for sentence in split_sentences(text):
        low = sentence.lower()
        if not any(marker in low for marker in EXCLUSION_MARKERS):
            continue
        category = _find_category(low)
        if sentence in seen_originals:
            continue
        seen_originals.add(sentence)
        exclusions.append(
            {
                "id": len(exclusions) + 1,
                "original": sentence,
                "category": category,
                "human": translate_exclusion(category, sentence),
            }
        )
    return exclusions

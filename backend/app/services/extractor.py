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
]

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _find_category(sentence_low: str) -> str:
    for category, keywords in CATEGORY_RULES:
        for kw in keywords:
            if kw in sentence_low:
                return category
    return "other"


_LINE_WRAP_START = re.compile(r"^[а-яё0-9«(]")


def split_sentences(text: str) -> List[str]:
    """Сначала делим по строкам, склеивая PDF-переносы, потом по предложениям.

    Строка считается продолжением предыдущей, если начинается со
    строчной буквы — в распознанном PDF именно так выглядит перенос
    длинного предложения. Заголовки секций (КАПС, «7.») и новые
    абзацы с заглавной не склеиваются.
    """
    raw_lines = [l.strip() for l in text.splitlines() if l.strip()]
    merged: List[str] = []
    for line in raw_lines:
        if merged and _LINE_WRAP_START.match(line):
            merged[-1] += " " + line
        else:
            merged.append(line)
    parts: List[str] = []
    for line in merged:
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
        if category == "other":
            continue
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

"""Извлечение условий полиса через GigaChat (LLM-путь пайплайна).

Модель возвращает строгий JSON: список покрытий и исключений с
категориями из фиксированного перечня (нужен, чтобы симуляция
«что если» и аудитор «дыр» работали без изменений) и «переводом
на человеческий» для каждого исключения.
"""
import json
import re
from typing import Dict, List

from app.services.gigachat import gigachat
from app.services.translator import COVERAGE_TITLES, translate_exclusion

VALID_CATEGORIES = {
    "damage", "theft", "nature", "glass", "alcohol", "offroad",
    "unofficial_repair", "terror", "tow", "assistance",
    "outpatient", "inpatient", "emergency", "diagnostics", "dental", "preexisting",
    "home_visit", "prophylaxis", "optics",
    "other",
}

SYSTEM_PROMPT = (
    "Ты — аналитик страховых полисов. Тебе дают текст полиса (КАСКО или ДМС) на русском языке.\n"
    "Задача:\n"
    "1) Найти, ЧТО покрывается (список coverage).\n"
    "2) Найти ВСЕ исключения из покрытия (список exclusions) — только явные пункты про то,\n"
    "   за что страховая НЕ платит.\n"
    "3) Для каждого исключения написать поле human — пересказ простым языком для клиента,\n"
    "   1–2 предложения, без канцелярита.\n"
    "Категорию каждого пункта выбери строго из перечня:\n"
    "КАСКО: damage, theft, nature, glass, alcohol, offroad, unofficial_repair, terror, tow, assistance.\n"
    "ДМС: outpatient (приёмы врачей), inpatient (стационар), emergency (скорая),\n"
    "diagnostics (анализы/МРТ/КТ), dental (стоматология), preexisting (хронические/предсуществующие),\n"
    "home_visit (вызов врача на дом), prophylaxis (чекапы/прививки), optics (офтальмология/очки).\n"
    "Не подходит ничего — ставь other.\n"
    "Ответ верни ТОЛЬКО валидный JSON без пояснений, по схеме:\n"
    '{"coverage": [{"category": "...", "title": "краткое название покрытия"}],'
    ' "exclusions": [{"original": "цитата из полиса", "category": "...", "human": "пересказ"}]}\n'
    "Если в тексте нет исключений — верни пустой список."
)


def _parse_json(raw: str) -> Dict:
    """Достаём JSON из ответа модели (устойчиво к ```json-обёрткам)."""
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ValueError("GigaChat не вернул JSON")
    return json.loads(match.group(0))


def _clamp_category(category: str) -> str:
    category = (category or "").strip().lower()
    return category if category in VALID_CATEGORIES else "other"


def extract_with_llm(text: str, client=None) -> Dict:
    """LLM-извлечение: та же структура, что у rule-based extractor.extract_*()."""
    client = client if client is not None else gigachat
    raw = client.chat(
        SYSTEM_PROMPT,
        text[:12_000],  # контекст модели ограничен — для демо берём начало полиса
        temperature=0.2,
    )
    data = _parse_json(raw)

    coverage: List[Dict] = []
    seen_categories = set()
    for item in data.get("coverage", []):
        if not isinstance(item, dict):
            continue
        category = _clamp_category(item.get("category", ""))
        if category in seen_categories:
            continue
        seen_categories.add(category)
        coverage.append(
            {"category": category, "title": item.get("title") or COVERAGE_TITLES.get(category, category)}
        )

    exclusions: List[Dict] = []
    for item in data.get("exclusions", []):
        if not isinstance(item, dict):
            continue
        category = _clamp_category(item.get("category", ""))
        original = (item.get("original") or "").strip()
        if not original:
            continue
        exclusions.append(
            {
                "id": len(exclusions) + 1,
                "original": original,
                "category": category,
                "human": (item.get("human") or "").strip() or translate_exclusion(category, original),
            }
        )
    return {"coverage": coverage, "exclusions": exclusions}

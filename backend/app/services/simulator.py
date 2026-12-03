"""Симуляция «что если» по 5 событиям (валидация кейса: совпадение с разметкой ≥ 80%)."""
from typing import List

from app.services.extractor import extract_coverage, extract_exclusions
from app.services.translator import COVERAGE_TITLES

EVENTS = [
    {"key": "crash_at_fault", "title": "ДТП по вине страхователя", "category": "damage"},
    {"key": "theft", "title": "Угон автомобиля", "category": "theft"},
    {"key": "nature", "title": "Стихийное бедствие (град, наводнение)", "category": "nature"},
    {"key": "drunk_crash", "title": "ДТП, если водитель был в состоянии опьянения", "category": "alcohol"},
    {"key": "glass_no_crash", "title": "Разбились стекло/фара без ДТП", "category": "glass"},
]


def simulate(text: str, event_key: str = None) -> List[dict]:
    coverage = {c["category"] for c in extract_coverage(text)}
    exclusions = {e["category"] for e in extract_exclusions(text)}
    events = EVENTS if event_key is None else [e for e in EVENTS if e["key"] == event_key]

    results: List[dict] = []
    for event in events:
        category = event["category"]
        if category in exclusions:
            verdict = "denied"
            reason = f"Полис исключает это событие ({COVERAGE_TITLES.get(category, category)})."
        elif category in coverage:
            verdict = "paid"
            reason = f"Покрытие «{COVERAGE_TITLES.get(category, category)}» есть в полисе."
        else:
            verdict = "hole"
            reason = (
                "В полисе нет ни покрытия, ни явного исключения — «дыра»: "
                "исход зависит от трактовки страховой."
            )
        results.append(
            {
                "event_key": event["key"],
                "title": event["title"],
                "verdict": verdict,
                "reason": reason,
            }
        )
    return results

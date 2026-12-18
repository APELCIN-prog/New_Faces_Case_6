"""Симуляция «что если» по 5 событиям (валидация кейса: совпадение с разметкой ≥ 80%)."""
from typing import Dict, List, Optional

from app.services.extractor import extract_coverage, extract_exclusions
from app.services.translator import COVERAGE_TITLES

EVENTS = [
    {"key": "crash_at_fault", "title": "ДТП по вине страхователя", "category": "damage"},
    {"key": "theft", "title": "Угон автомобиля", "category": "theft"},
    {"key": "nature", "title": "Стихийное бедствие (град, наводнение)", "category": "nature"},
    {"key": "drunk_crash", "title": "ДТП, если водитель был в состоянии опьянения", "category": "alcohol"},
    {"key": "glass_no_crash", "title": "Разбились стекло/фара без ДТП", "category": "glass"},
]

# События «что если» для ДМС: обращения за медпомощью, не ДТП с автомобилем.
DMS_EVENTS = [
    {"key": "flu_visit", "title": "Простуда — приём терапевта в клинике", "category": "outpatient"},
    {"key": "appendicitis", "title": "Аппендицит — срочная операция в стационаре", "category": "inpatient"},
    {"key": "toothache", "title": "Разболелся зуб — лечение у стоматолога", "category": "dental"},
    {"key": "ambulance_call", "title": "Вызов скорой помощи на дом", "category": "emergency"},
    {"key": "mrt_scan", "title": "Назначили МРТ-обследование", "category": "diagnostics"},
]

# События «что если» для ОСАГО: ответственность перед третьими лицами.
OSAGO_EVENTS = [
    {"key": "crash_liability", "title": "ДТП по вашей вине — вред автомобилю потерпевшего", "category": "third_party_liability"},
    {"key": "injury_liability", "title": "Вред здоровью потерпевшего при ДТП", "category": "third_party_liability"},
    {"key": "euro_protocol_case", "title": "Оформили ДТП по европротоколу, без полиции", "category": "europe_protocol"},
    {"key": "drunk_liability", "title": "ДТП, если за рулём был пьяный водитель", "category": "alcohol"},
    {"key": "own_damage", "title": "Повредили собственную машину — свой ремонт", "category": "damage"},
]


def _events_for(text: str) -> List[dict]:
    """Продукт по упоминанию в тексте: ОСАГО/ДМС получают свои события."""
    upper = text[:2000].upper()
    if "ОСАГО" in upper:
        return OSAGO_EVENTS
    return DMS_EVENTS if "ДМС" in upper else EVENTS


def simulate(
    text: str,
    event_key: Optional[str] = None,
    coverage: Optional[List[Dict]] = None,
    exclusions: Optional[List[Dict]] = None,
    question: Optional[str] = None,
    llm_client=None,
) -> List[dict]:
    if question is not None and question.strip():
        from app.services.question_qa import answer_policy_question

        return [
            answer_policy_question(
                policy_text=text,
                question=question,
                coverage=coverage,
                exclusions=exclusions,
                llm_client=llm_client,
            )
        ]

    coverage_items = coverage if coverage is not None else extract_coverage(text)
    exclusion_items = exclusions if exclusions is not None else extract_exclusions(text)
    coverage_cats = {c["category"] for c in coverage_items}
    exclusion_cats = {e["category"] for e in exclusion_items}
    pool = _events_for(text)
    events = pool if event_key is None else [e for e in pool if e["key"] == event_key]

    results: List[dict] = []
    for event in events:
        category = event["category"]
        if category in exclusion_cats:
            verdict = "denied"
            reason = f"Полис исключает это событие ({COVERAGE_TITLES.get(category, category)})."
        elif category in coverage_cats:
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

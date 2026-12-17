"""Детерминированная оценка страхового полиса по шкале 1–10 (/api/v1/policy/score).

Формула строго детерминированная (без вызова LLM для выставления балла):
  старт 10
    → минус за каждую «дыру» покрытия по её важности (severity)
    → минус за исключения сверх базовой рыночной нормы
    → минус за переплату относительно вилки калькулятора (calculator.compare_premium)
  итоговый балл ограничивается диапазоном [1, 10].

Границы для карточки UI:
  8–10 → level="good",    verdict="берите"
  5–7  → level="warning", verdict="есть риски"
  1–4  → level="bad",     verdict="не советуем"
"""
from typing import Dict, List, Optional, Tuple

from app.services import calculator
from app.services.auditor import load_base_rules
from app.services.extractor import extract_coverage, extract_exclusions
from app.services.translator import COVERAGE_TITLES

START_SCORE = 10
MIN_SCORE = 1
MAX_SCORE = 10

# (severity, штраф_в_баллах) для отсутствующих стандартных пунктов покрытия КАСКО
HOLE_SEVERITY_WEIGHTS: Dict[str, Tuple[str, int]] = {
    "damage": ("high", 3),
    "theft": ("high", 3),
    "nature": ("high", 2),
    "glass": ("medium", 1),
    "tow": ("low", 1),
    "assistance": ("low", 1),
}

# Типовые рыночные исключения, присутствующие почти в любом договоре КАСКО
BASELINE_EXCLUSION_CATEGORIES = {"alcohol", "terror", "offroad", "unofficial_repair"}
EXCLUSION_COUNT_NORM = 4
MAX_EXCLUSIONS_PENALTY = 3


def _verdict_band(score: int) -> Tuple[str, str]:
    if score >= 8:
        return "good", "берите"
    if score >= 5:
        return "warning", "есть риски"
    return "bad", "не советуем"


def score_policy(
    text: str,
    coverage: Optional[List[Dict]] = None,
    exclusions: Optional[List[Dict]] = None,
    premium_comparison: Optional[Dict] = None,
    product: str = "casco",
) -> Dict:
    """Рассчитывает оценку полиса 1–10, три составляющие штрафа и список всех вычетов."""
    coverage_items = coverage if coverage is not None else extract_coverage(text)
    exclusion_items = exclusions if exclusions is not None else extract_exclusions(text)
    premium_info = premium_comparison if premium_comparison is not None else calculator.compare_premium(text)

    base = load_base_rules()
    standard = base.get(product, {}).get("standard_coverage", [])
    covered_cats = {item["category"] for item in coverage_items}

    deductions: List[Dict] = []

    # 1. Вычеты за «дыры» стандартного покрытия по severity
    coverage_penalty = 0
    missing_count = 0
    for std_item in standard:
        cat = std_item["category"]
        if cat in covered_cats:
            continue
        missing_count += 1
        title = std_item.get("title") or COVERAGE_TITLES.get(cat, cat)
        severity, penalty = HOLE_SEVERITY_WEIGHTS.get(cat, ("medium", 1))
        coverage_penalty += penalty
        deductions.append(
            {
                "source": "coverage",
                "severity": severity,
                "points": -penalty,
                "category": cat,
                "reason": f"−{penalty}: нет покрытия «{title}»",
            }
        )

    if not standard:
        coverage_note = (
            "Эталон покрытия для этого продукта в базе правил не задан "
            "— составляющая «покрытие» не оценивалась."
        )
    elif missing_count == 0:
        coverage_note = f"Все {len(standard)} базовых рисков покрыты (штраф 0)."
    else:
        coverage_note = (
            f"Не хватает {missing_count} из {len(standard)} базовых пунктов покрытия "
            f"(вычет −{coverage_penalty})."
        )

    # 2. Вычеты за исключения сверх рыночной нормы
    exclusions_penalty = 0
    non_baseline = [
        exc for exc in exclusion_items
        if exc.get("category") not in BASELINE_EXCLUSION_CATEGORIES
    ]
    seen_non_baseline_cats = []
    for exc in non_baseline:
        cat = exc.get("category", "other")
        if cat not in seen_non_baseline_cats:
            seen_non_baseline_cats.append(cat)

    # Штрафуем нетиповые исключения (когда базовые риски вроде стёкол/стихии/эвакуации прямо запрещены)
    if seen_non_baseline_cats:
        non_base_pts = min(2, max(1, (len(seen_non_baseline_cats) + 1) // 2))
        exclusions_penalty += non_base_pts
        cat_labels = ", ".join(COVERAGE_TITLES.get(c, c) for c in seen_non_baseline_cats[:3])
        deductions.append(
            {
                "source": "exclusions",
                "severity": "medium" if non_base_pts >= 2 else "low",
                "points": -non_base_pts,
                "category": seen_non_baseline_cats[0],
                "reason": (
                    f"−{non_base_pts}: прямые отказы сверх типовой нормы "
                    f"({len(seen_non_baseline_cats)} кат.: {cat_labels})"
                ),
            }
        )

    # Дополнительно проверяем общее количество пунктов-исключений сверх нормы (4)
    excess_count = len(exclusion_items) - EXCLUSION_COUNT_NORM
    if excess_count >= 2 and exclusions_penalty < MAX_EXCLUSIONS_PENALTY:
        extra_pts = min(1, MAX_EXCLUSIONS_PENALTY - exclusions_penalty)
        if extra_pts > 0:
            exclusions_penalty += extra_pts
            deductions.append(
                {
                    "source": "exclusions",
                    "severity": "low",
                    "points": -extra_pts,
                    "category": None,
                    "reason": (
                        f"−{extra_pts}: перегруженный раздел исключений "
                        f"({len(exclusion_items)} пунктов при норме до {EXCLUSION_COUNT_NORM})"
                    ),
                }
            )

    if exclusions_penalty == 0:
        exclusions_note = (
            f"Исключения в пределах типовой рыночной нормы ({len(exclusion_items)} шт., штраф 0)."
        )
    else:
        exclusions_note = (
            f"Найдено {len(exclusion_items)} исключений, включая жёсткие оговорки сверх нормы "
            f"(вычет −{exclusions_penalty})."
        )

    # 3. Вычет за переплату по калькулятору КАСКО (calculator.compare_premium)
    price_penalty = 0
    if premium_info.get("found"):
        verdict = premium_info.get("verdict")
        ratio = float(premium_info.get("ratio") or 1.0)
        actual_prem = premium_info.get("premium")
        typical_prem = (premium_info.get("fair_prices") or {}).get("typical_price")
        overpay_pct = max(0, round((ratio - 1.0) * 100))

        if verdict == "overpaid":
            price_penalty = 3 if ratio >= 1.5 else 2
            severity = "high" if price_penalty >= 3 else "medium"
            deductions.append(
                {
                    "source": "price",
                    "severity": severity,
                    "points": -price_penalty,
                    "category": "price",
                    "reason": (
                        f"−{price_penalty}: переплата ~{overpay_pct}% относительно рыночной оценки "
                        f"({actual_prem:,} ₽ при типичной ~{typical_prem:,} ₽)".replace(",", " ")
                    ),
                }
            )
            price_note = (
                f"Премия {actual_prem:,} ₽ выше справедливой вилки (~+{overpay_pct}%, вычет −{price_penalty})."
                .replace(",", " ")
            )
        elif verdict == "suspiciously_cheap":
            price_note = (
                f"Премия {actual_prem:,} ₽ заметно ниже рынка (отношение {ratio}) — "
                "штрафа за переплату нет, но внимательно проверьте исключения."
            ).replace(",", " ")
        else:
            price_note = (
                f"Премия {actual_prem:,} ₽ в справедливом рыночном коридоре (штраф 0)."
                .replace(",", " ")
            )
    else:
        price_note = premium_info.get("note") or "Премия в тексте не указана — штраф за цену 0."

    raw_score = START_SCORE - coverage_penalty - exclusions_penalty - price_penalty
    final_score = max(MIN_SCORE, min(MAX_SCORE, raw_score))
    level, verdict_label = _verdict_band(final_score)

    return {
        "score": final_score,
        "max_score": MAX_SCORE,
        "level": level,
        "verdict": verdict_label,
        "breakdown": {
            "coverage_penalty": coverage_penalty,
            "exclusions_penalty": exclusions_penalty,
            "price_penalty": price_penalty,
            "coverage_note": coverage_note,
            "exclusions_note": exclusions_note,
            "price_note": price_note,
        },
        "deductions": deductions,
        "premium_comparison": premium_info,
    }

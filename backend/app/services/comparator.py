"""Сравнение двух страховых полисов по категориям покрытий и исключений."""
from typing import Dict, List, Tuple

from app.services.auditor import load_base_rules
from app.services.extractor import CATEGORY_RULES
from app.services.translator import COVERAGE_TITLES

EXTRA_TITLES = {
    "other": "Прочие ограничения и оговорки",
}


def _category_title(category: str, titles_from_items: Dict[str, str]) -> str:
    return (
        COVERAGE_TITLES.get(category)
        or EXTRA_TITLES.get(category)
        or titles_from_items.get(category)
        or category
    )


def _ordered_categories(analysis_a: Dict, analysis_b: Dict, product: str = "casco") -> List[str]:
    """Стабильный порядок категорий: базовые покрытия продукта → правила extractor → прочие."""
    base = load_base_rules()
    standard_cats = [
        item["category"]
        for item in base.get(product, {}).get("standard_coverage", [])
    ]
    present = set(standard_cats)
    for analysis in (analysis_a, analysis_b):
        for cov in analysis.get("coverage", []):
            present.add(cov["category"])
        for exc in analysis.get("exclusions", []):
            present.add(exc["category"])

    ordered: List[str] = []
    seen = set()
    for cat in standard_cats + [c for c, _ in CATEGORY_RULES] + ["other"]:
        if cat in present and cat not in seen:
            ordered.append(cat)
            seen.add(cat)
    for cat in sorted(present):
        if cat not in seen:
            ordered.append(cat)
            seen.add(cat)
    return ordered


def _evaluate_side(
    category: str,
    coverage_cats: set,
    exclusions_by_cat: Dict[str, List[Dict]],
) -> Tuple[str, Tuple[int, int], List[Dict]]:
    """Возвращает (status, rank_tuple, exclusions_for_category).

    Ранг для клиента:
      (3, 0)   — покрыто без оговорок-исключений в этой категории
      (2, -N)  — покрыто, но есть N уточняющих исключений
      (1, 0)   — в тексте не упомянуто («дыра» / нет ограничения)
      (0, -N)  — явно исключено (чем больше исключений, тем строже полис)
    """
    excs = exclusions_by_cat.get(category, [])
    in_cov = category in coverage_cats
    if in_cov and not excs:
        return "covered", (3, 0), excs
    if in_cov and excs:
        return "covered", (2, -len(excs)), excs
    if excs:
        return "excluded", (0, -len(excs)), excs
    return "missing", (1, 0), excs


def _build_verdict(
    title: str,
    label_a: str,
    label_b: str,
    status_a: str,
    status_b: str,
    excs_a: List[Dict],
    excs_b: List[Dict],
    winner: str,
) -> str:
    if winner == "equal":
        if status_a == "covered":
            if excs_a:
                return f"В обоих полисах категория «{title}» покрыта с оговорками ({len(excs_a)} шт.)."
            return f"Оба полиса покрывают «{title}»."
        if status_a == "excluded":
            return f"Оба полиса одинаково исключают «{title}»."
        return f"В обоих полисах «{title}» не упомянуто («дыра» покрытия)."

    worse_label = label_b if winner == "a" else label_a
    better_label = label_a if winner == "a" else label_b
    worse_status = status_b if winner == "a" else status_a
    better_status = status_a if winner == "a" else status_b
    worse_excs = excs_b if winner == "a" else excs_a
    better_excs = excs_a if winner == "a" else excs_b

    if better_status == "covered" and worse_status == "excluded":
        return (
            f"{worse_label} хуже по «{title}»: риск явно исключён, "
            f"тогда как в «{better_label}» он покрыт."
        )
    if better_status == "covered" and worse_status == "missing":
        return (
            f"{worse_label} хуже по «{title}»: покрытие не указано («дыра»), "
            f"тогда как в «{better_label}» оно есть."
        )
    if better_status == "covered" and worse_status == "covered":
        return (
            f"{worse_label} хуже по «{title}»: действуют дополнительные исключения "
            f"({len(worse_excs)} против {len(better_excs)} в «{better_label}»)."
        )
    if better_status == "missing" and worse_status == "excluded":
        return (
            f"{worse_label} хуже по «{title}»: условие прямо исключено "
            f"(в «{better_label}» такого запрета нет)."
        )
    return (
        f"{worse_label} хуже по «{title}»: строже ограничения "
        f"({len(worse_excs)} исключ. против {len(better_excs)} в «{better_label}»)."
    )


def compare_policies(
    analysis_a: Dict,
    analysis_b: Dict,
    label_a: str = "Полис A",
    label_b: str = "Полис B",
    product: str = "casco",
) -> Dict:
    """Сравнивает два результата извлечения ({coverage, exclusions}) по категориям."""
    cov_a = {item["category"] for item in analysis_a.get("coverage", [])}
    cov_b = {item["category"] for item in analysis_b.get("coverage", [])}

    titles_from_items: Dict[str, str] = {}
    for analysis in (analysis_a, analysis_b):
        for item in analysis.get("coverage", []):
            if item.get("title"):
                titles_from_items.setdefault(item["category"], item["title"])

    excs_a_by_cat: Dict[str, List[Dict]] = {}
    for exc in analysis_a.get("exclusions", []):
        excs_a_by_cat.setdefault(exc["category"], []).append(exc)

    excs_b_by_cat: Dict[str, List[Dict]] = {}
    for exc in analysis_b.get("exclusions", []):
        excs_b_by_cat.setdefault(exc["category"], []).append(exc)

    categories_out: List[Dict] = []
    a_worse_in: List[str] = []
    b_worse_in: List[str] = []

    for cat in _ordered_categories(analysis_a, analysis_b, product=product):
        title = _category_title(cat, titles_from_items)
        status_a, rank_a, excs_a = _evaluate_side(cat, cov_a, excs_a_by_cat)
        status_b, rank_b, excs_b = _evaluate_side(cat, cov_b, excs_b_by_cat)

        if rank_a > rank_b:
            winner = "a"
        elif rank_b > rank_a:
            winner = "b"
        else:
            winner = "equal"

        verdict = _build_verdict(
            title=title,
            label_a=label_a,
            label_b=label_b,
            status_a=status_a,
            status_b=status_b,
            excs_a=excs_a,
            excs_b=excs_b,
            winner=winner,
        )

        if winner == "b":
            a_worse_in.append(verdict)
        elif winner == "a":
            b_worse_in.append(verdict)

        categories_out.append(
            {
                "category": cat,
                "title": title,
                "policy_a_status": status_a,
                "policy_b_status": status_b,
                "policy_a_exclusions": excs_a,
                "policy_b_exclusions": excs_b,
                "winner": winner,
                "verdict": verdict,
            }
        )

    if not a_worse_in and not b_worse_in:
        summary = f"«{label_a}» и «{label_b}» совпадают по проверенным категориям покрытия и исключений."
    elif len(b_worse_in) > len(a_worse_in):
        summary = (
            f"«{label_a}» выгоднее по условиям покрытия: превосходит «{label_b}» "
            f"в {len(b_worse_in)} кат., уступает в {len(a_worse_in)} кат."
        )
    elif len(a_worse_in) > len(b_worse_in):
        summary = (
            f"«{label_b}» выгоднее по условиям покрытия: превосходит «{label_a}» "
            f"в {len(a_worse_in)} кат., уступает в {len(b_worse_in)} кат."
        )
    else:
        summary = (
            f"Компромиссное сравнение: у «{label_a}» преимущество в {len(b_worse_in)} кат., "
            f"у «{label_b}» — в {len(a_worse_in)} кат."
        )

    return {
        "label_a": label_a,
        "label_b": label_b,
        "categories": categories_out,
        "a_worse_in": a_worse_in,
        "b_worse_in": b_worse_in,
        "summary": summary,
    }

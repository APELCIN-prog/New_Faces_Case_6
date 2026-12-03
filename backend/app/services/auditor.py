"""Агент-аудитор «дыр»: сравнивает полис с базой публичных правил.

Слайд: «находит, чего в покрытии не хватает»; ablation-аудит + 30% полноты.
"""
import json
from pathlib import Path
from typing import Dict, List

BASE_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "base_rules.json"


def load_base_rules() -> Dict:
    with open(BASE_RULES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def audit_policy(text: str, product: str = "casco") -> Dict:
    from app.services.extractor import extract_coverage

    base = load_base_rules()
    standard = base[product]["standard_coverage"]
    have = {c["category"] for c in extract_coverage(text)}

    missing: List[Dict] = []
    for item in standard:
        if item["category"] not in have:
            missing.append(
                {
                    "category": item["category"],
                    "title": item["title"],
                }
            )
    return {
        "missing_coverage": missing,
        "holes_note": (
            f"Из {len(standard)} стандартных пунктов покрытия в полисе найдено {len(standard) - len(missing)}. "
            "Отсутствующие пункты — потенциальные «дыры» полиса."
        ),
    }

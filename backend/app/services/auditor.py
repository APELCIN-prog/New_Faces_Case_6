"""Агент-аудитор «дыр»: сравнивает полис с базой эталонных рисков и RAG-корпусом правил.

Два контура проверки:
1. Детерминированный эталон `data/base_rules.json` — находит отсутствующие
   стандартные пункты покрытия (`missing_coverage`, вклад в ablation ≥ +30%).
2. LangGraph-контур по корпусу `data/rules_raw/` в ChromaDB:
   `retrieve → extract → verify → verdict` — сопоставляет условия полиса
   с нормами и отсекает любые неподтверждённые цитаты на шаге `verify`.
   При недоступности ChromaDB/LangGraph работает бесшовный фолбэк на `base_rules.json`
   с кодом 200 и пояснением в поле `note`.
"""
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "base_rules.json"


def load_base_rules() -> Dict:
    with open(BASE_RULES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def audit_policy(
    text: str,
    product: str = "casco",
    coverage: Optional[List[Dict]] = None,
    exclusions: Optional[List[Dict]] = None,
    rag_store: Any = None,
    llm_client: Any = None,
    use_rag: bool = True,
) -> Dict:
    from app.services.extractor import extract_coverage, extract_exclusions

    base = load_base_rules()
    product_key = product if product in base else "casco"
    standard = base[product_key]["standard_coverage"]
    coverage_items = coverage if coverage is not None else extract_coverage(text)
    exclusion_items = exclusions if exclusions is not None else extract_exclusions(text)
    have = {c["category"] for c in coverage_items}

    missing: List[Dict] = []
    for item in standard:
        if item["category"] not in have:
            missing.append(
                {
                    "category": item["category"],
                    "title": item["title"],
                }
            )

    base_note = (
        f"Из {len(standard)} стандартных пунктов покрытия в полисе найдено {len(standard) - len(missing)}. "
        "Отсутствующие пункты — потенциальные «дыры» полиса."
    )

    if not use_rag:
        return {
            "missing_coverage": missing,
            "holes_note": base_note,
            "rag_findings": [],
            "verified_count": 0,
            "rejected_hallucinations": 0,
            "audit_mode": "base_rules_fallback",
            "note": "RAG-контур отключён — использован базовый эталон base_rules.json",
        }

    try:
        from app.services.rag_audit import run_rag_audit

        rag_result = run_rag_audit(
            policy_text=text,
            product=product,
            coverage=coverage_items,
            exclusions=exclusion_items,
            missing_coverage=missing,
            rag_store=rag_store,
            llm_client=llm_client,
        )
        rag_findings = rag_result["rag_findings"]
        verified_count = rag_result["verified_count"]
        rejected_count = rag_result["rejected_hallucinations"]
        audit_mode = rag_result["audit_mode"]
        note = rag_result["note"]
    except Exception as exc:
        return {
            "missing_coverage": missing,
            "holes_note": base_note,
            "rag_findings": [],
            "verified_count": 0,
            "rejected_hallucinations": 0,
            "audit_mode": "base_rules_fallback",
            "note": f"RAG-корпус недоступен ({type(exc).__name__}) — использован фолбэк base_rules.json",
        }

    if verified_count > 0:
        holes_note = (
            f"{base_note} Сверка с нормативным корпусом (ChromaDB + LangGraph verify): "
            f"подтверждено {verified_count} норм."
        )
    else:
        holes_note = base_note

    return {
        "missing_coverage": missing,
        "holes_note": holes_note,
        "rag_findings": rag_findings,
        "verified_count": verified_count,
        "rejected_hallucinations": rejected_count,
        "audit_mode": audit_mode,
        "note": note,
    }

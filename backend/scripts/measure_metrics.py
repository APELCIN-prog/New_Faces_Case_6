"""Замер метрик кейса по золотой разметке data/markup.csv (Артём).

Считает три метрики со слайда кейса и печатает markdown-таблицу,
пригодную для презентации:

1. Ц1 — precision извлечения исключений (цель ≥ 0.85), recall и точность
   категорий. Базовая линия — rules-режим; с ключом GigaChat путь llm
   считается тем же скриптом (extraction_mode берётся из конфига).
2. Ц2 — совпадение симуляции «что если» с разметкой (цель ≥ 80%).
3. Ц3 — ablation аудитора «дыр»: полнота с базой публичных правил против
   полноты «симуляции без базы» (цель: вклад базы ≥ +30 п.п.).

Запуск:
    python backend/scripts/measure_metrics.py [--out docs/metrics-baseline.md]

Правило (промт Артёма, п.4): никогда не подменять реальный замер оценкой
«на глаз» — только прогон.
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.auditor import audit_policy, load_base_rules  # noqa: E402
from app.services.extractor import extract_exclusions  # noqa: E402
from app.services.llm import extraction_mode  # noqa: E402
from app.services.simulator import EVENTS, simulate  # noqa: E402

MARKUP = ROOT / "data" / "markup.csv"

POLICY_FILES = {
    "strakhgarant": "sample_policy_full.txt",
    "meridian": "sample_policy_cheap.txt",
    "demo_short": "sample_policy.txt",
}

GOALS = {"precision": 0.85, "simulation": 0.80, "ablation_gain": 0.30}


def load_markup() -> dict:
    """policy -> {'exclusions': {fragment: category}, 'coverage': set(category)}"""
    result = {p: {"exclusions": {}, "coverage": set()} for p in POLICY_FILES}
    with open(MARKUP, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            bucket = result[row["policy"]]
            if row["type"] == "exclusion":
                bucket["exclusions"][row["fragment"]] = row["category"]
            elif row["type"] == "coverage":
                bucket["coverage"].add(row["category"])
    return result


def measure_extraction(text: str, golden_exclusions: dict):
    """Ц1: извлечение исключений против золотого набора."""
    found = {e["original"]: e["category"] for e in extract_exclusions(text)}
    tp, cat_mismatch, fn, fp = 0, 0, [], []
    for frag, cat in golden_exclusions.items():
        if frag in found:
            if found[frag] == cat:
                tp += 1
            else:
                cat_mismatch += 1
        else:
            fn.append(frag)
    for frag in found:
        if frag not in golden_exclusions:
            fp.append(frag)
    precision = tp / (tp + cat_mismatch + len(fp)) if (tp + cat_mismatch + len(fp)) else 0.0
    recall = tp / len(golden_exclusions) if golden_exclusions else 0.0
    return {
        "tp": tp, "fp": len(fp), "fn": len(fn), "cat_mismatch": cat_mismatch,
        "precision": precision, "recall": recall,
    }


def measure_simulation(text: str, golden: dict):
    """Ц2: вердикты симуляции против ожиданий из разметки."""
    expected = {}
    for event in EVENTS:
        cat = event["category"]
        if cat in golden["exclusions"].values():
            expected[event["key"]] = "denied"
        elif cat in golden["coverage"]:
            expected[event["key"]] = "paid"
        else:
            expected[event["key"]] = "hole"
    actual = {s["event_key"]: s["verdict"] for s in simulate(text)}
    matched = sum(1 for k, v in expected.items() if actual.get(k) == v)
    return {"matched": matched, "total": len(expected), "agreement": matched / len(expected)}


def measure_audit_ablation(text: str, golden: dict):
    """Ц3: полнота дыр аудитором (с базой) против «симуляции без базы».

    Плюс счётчики RAG-контура (retrieve → extract → verify → verdict):
    verified_count / rejected_hallucinations — анти-галлюцинационные цифры
    для слайдов; в rules-фолбэке честно 0/0 с audit_mode.
    """
    standard = {c["category"] for c in load_base_rules()["casco"]["standard_coverage"]}
    golden_holes = standard - golden["coverage"]

    audit_result = audit_policy(text)
    found_audit = {m["category"] for m in audit_result["missing_coverage"]}
    completeness = len(found_audit & golden_holes) / len(golden_holes) if golden_holes else 1.0

    sim_verdicts = {s["event_key"]: s["verdict"] for s in simulate(text)}
    sim_hole_cats = {
        e["category"] for e in EVENTS if sim_verdicts.get(e["key"]) == "hole"
    }
    sim_completeness = len(sim_hole_cats & golden_holes) / len(golden_holes) if golden_holes else 1.0

    return {
        "golden_holes": len(golden_holes),
        "audit_found": len(found_audit & golden_holes),
        "audit_completeness": completeness,
        "sim_completeness": sim_completeness,
        "ablation_gain": completeness - sim_completeness,
        "verified_count": audit_result.get("verified_count", 0),
        "rejected_hallucinations": audit_result.get("rejected_hallucinations", 0),
        "audit_mode": audit_result.get("audit_mode", "base_rules_fallback"),
    }


def run() -> str:
    markup = load_markup()
    texts = {
        p: (ROOT / "data" / f).read_text(encoding="utf-8")
        for p, f in POLICY_FILES.items()
    }

    extraction = {p: measure_extraction(texts[p], markup[p]["exclusions"]) for p in texts}
    simulation = {p: measure_simulation(texts[p], markup[p]) for p in texts}
    ablation = {p: measure_audit_ablation(texts[p], markup[p]) for p in texts}

    total_golden = sum(len(markup[p]["exclusions"]) for p in texts)
    tp = sum(e["tp"] for e in extraction.values())
    fp = sum(e["fp"] for e in extraction.values())
    cat_mm = sum(e["cat_mismatch"] for e in extraction.values())
    fn = sum(e["fn"] for e in extraction.values())
    precision = tp / (tp + fp + cat_mm) if (tp + fp + cat_mm) else 0.0
    recall = tp / total_golden if total_golden else 0.0
    cat_accuracy = tp / (tp + cat_mm) if (tp + cat_mm) else 0.0

    sim_matched = sum(s["matched"] for s in simulation.values())
    sim_total = sum(s["total"] for s in simulation.values())
    sim_agreement = sim_matched / sim_total if sim_total else 0.0

    audit_c = sum(a["audit_completeness"] for a in ablation.values()) / len(ablation)
    sim_c = sum(a["sim_completeness"] for a in ablation.values()) / len(ablation)
    ablation_gain = audit_c - sim_c

    # счётчики RAG-контура (verify): анти-галлюцинационные цифры для слайдов
    verified_total = sum(a["verified_count"] for a in ablation.values())
    rejected_total = sum(a["rejected_hallucinations"] for a in ablation.values())
    rag_modes = {a["audit_mode"] for a in ablation.values()}
    rag_mode = ", ".join(sorted(rag_modes))

    lines = [
        "# Метрики «Страхового разбора» — базовая линия",
        "",
        f"Режим извлечения: `{extraction_mode()}` · Разметка: `data/markup.csv` "
        f"({total_golden} исключений в золотом наборе)",
        "",
        "| Метрика кейса | Значение | Цель | Статус |",
        "|---|---|---|---|",
        f"| Ц1. Precision извлечения исключений | {precision:.2f} | ≥ {GOALS['precision']:.2f} | "
        f"{'✅' if precision >= GOALS['precision'] else '❌'} |",
        f"| Ц1. Recall извлечения | {recall:.2f} | — | см. пропуски ниже |",
        f"| Ц1. Точность категорий | {cat_accuracy:.2f} | — | {'✅' if cat_accuracy == 1.0 else '❌'} |",
        f"| Ц2. Совпадение симуляции с разметкой | {sim_agreement:.2f} | ≥ {GOALS['simulation']:.2f} | "
        f"{'✅' if sim_agreement >= GOALS['simulation'] else '❌'} |",
        f"| Ц3. Полнота дыр: аудит с базой правил | {audit_c:.2f} | — | — |",
        f"| Ц3. Ablation: без базы (симуляция) | {sim_c:.2f} | — | — |",
        f"| Ц3. Вклад базы правил | +{ablation_gain:.2f} | ≥ +{GOALS['ablation_gain']:.2f} | "
        f"{'✅' if ablation_gain >= GOALS['ablation_gain'] else '❌'} |",
        f"| Ц3. RAG verify: подтверждено норм | {verified_total} | — | — |",
        f"| Ц3. RAG verify: отброшено галлюцинаций | {rejected_total} | — | — |",
        f"| Ц3. RAG-контур | {rag_mode} | — | "
        f"{'llm-режим' if 'rag' in rag_mode and 'fallback' not in rag_mode else 'фолбэк: база правил'} |",
        "",
        "## По полисам",
        "",
        "| Полис | TP | FP | FN | кат. | precision | recall | симуляция | дыры (аудит) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for p in texts:
        e, s, a = extraction[p], simulation[p], ablation[p]
        lines.append(
            f"| {p} | {e['tp']} | {e['fp']} | {e['fn']} | {e['cat_mismatch']} "
            f"| {e['precision']:.2f} | {e['recall']:.2f} | {s['agreement']:.2f} "
            f"| {a['audit_found']}/{a['golden_holes']} |"
        )
    lines += [
        "",
        "## Пропущенные исключения (FN)",
        "",
    ]
    for p in texts:
        for frag in [f for f in markup[p]["exclusions"] if f not in
                    {e["original"] for e in extract_exclusions(texts[p])}]:
            lines.append(f"- **{p}**: {frag}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    # Windows-консоль по умолчанию cp1251 — не умеет ≥/✅; переводим stdout в UTF-8
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Замер метрик кейса по markup.csv")
    parser.add_argument("--out", default=None, help="куда сохранить markdown (по умолчанию только stdout)")
    args = parser.parse_args()

    report = run()
    print(report)
    if args.out:
        path = ROOT / args.out
        path.write_text(report, encoding="utf-8")
        print(f"Сохранено: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

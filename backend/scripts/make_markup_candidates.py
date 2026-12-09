"""Генератор кандидатной разметки для data/markup.csv (Артём, неделя 1).

Процесс по плану команды:
1. Кандидаты генерируются ПРОГРАММНО: экстрактор проходит по всем
   data/sample_policy*.txt и собирает фрагменты трёх типов:
   - exclusion  — предложения с маркерами исключений;
   - coverage   — предложения с маркерами покрытия;
   - neutral    — «похожие на исключения» нейтральные пункты (упоминание
     «не выплачивается», «не застраховано» и т.п. без реального исключения)
     — это true negatives, без них precision не посчитать честно.
2. Итоговый data/markup.csv проверяется человеком: каждая строка
   получает финальную категорию, «правильный» человеческий перевод
   и confidence.

Запуск:
    python backend/scripts/make_markup_candidates.py [--out data/markup_candidates.csv]
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.extractor import (  # noqa: E402
    COVERAGE_MARKERS,
    EXCLUSION_MARKERS,
    split_sentences,
)

POLICIES = {
    "strakhgarant": "sample_policy_full.txt",
    "meridian": "sample_policy_cheap.txt",
    "demo_short": "sample_policy.txt",
}

# Слова-приманки: предложение выглядит «негативно», но исключением не является
NEUTRAL_TRAPS = [
    "не застраховано",
    "не подлежащая выплате",
    "не подлежит выплате",
    "не превышающий размер франшизы",
    "не вправе",
    "не являются страховыми",
    "не предусмотренные",
    "не сохраняется",
    "дисциплина",
]


def classify(fragment: str) -> str:
    low = fragment.lower()
    if any(m in low for m in EXCLUSION_MARKERS):
        return "exclusion"
    if any(m in low for m in COVERAGE_MARKERS):
        return "coverage"
    if any(t in low for t in NEUTRAL_TRAPS):
        return "neutral"
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", default=str(ROOT / "data" / "markup_candidates.csv"),
        help="куда записать кандидатную разметку",
    )
    args = parser.parse_args()

    rows = []
    for policy, filename in POLICIES.items():
        text = (ROOT / "data" / filename).read_text(encoding="utf-8")
        for i, fragment in enumerate(split_sentences(text), start=1):
            ftype = classify(fragment)
            if not ftype:
                continue
            rows.append(
                {
                    "policy": policy,
                    "id": f"{policy}-{i:02d}",
                    "fragment": fragment,
                    "type": ftype,
                    "category": "",  # заполняется при ревью
                    "human": "",     # заполняется при ревью
                    "confidence": "",  # заполняется при ревью
                }
            )

    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)

    by_type = {}
    for r in rows:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    print(f"OK: {args.out} ({len(rows)} кандидатов: {by_type})")


if __name__ == "__main__":
    main()

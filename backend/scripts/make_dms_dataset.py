"""Генератор синтетического датасета ДМС (Артём, по образцу КАСКО).

Факторы — профиль застрахованного человека и программа:
- age_years — возраст (главный тарифный фактор ДМС);
- gender — пол (м/ж, категориальный);
- region — регион (стоимость медицины);
- program — уровень покрытия (базовая/стандартная/расширенная/премиум);
- chronic_count — число хронических заболеваний (0..3);
- sport — активный спорт (0/1, повышающий риск травм).

Премия считается демо-формулой страховщика + мультипликативный шум ±8%.
Датасет полностью синтетический: никаких реальных ПДн и медицинских
данных (правило команды и НФТ из docs/tz.md).

Запуск:
    python backend/scripts/make_dms_dataset.py [--rows 10000] [--seed 42]
"""
import argparse
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FEATURES = ["age_years", "gender", "region", "program", "chronic_count", "sport"]

GENDER_MULT = {"м": 1.00, "ж": 1.03}
REGIONS = {"Москва": 1.35, "Санкт-Петербург": 1.15, "Екатеринбург": 1.00, "Другой регион": 0.90}
PROGRAM_MULT = {"базовая": 0.80, "стандартная": 1.00, "расширенная": 1.45, "премиум": 2.20}

BASE_RUB = 25_000      # базовая годовая премия
FIXED_RUB = 3_000     # фиксированная часть (административные расходы)
NOISE = 0.08          # ± 8% мультипликативный шум


def premium(age: int, gender: str, region: str, program: str, chronic: int, sport: int) -> float:
    """Демо-тарифная формула ДМС (для синтетики, не рыночные тарифы)."""
    age_mult = 1.0 + 0.035 * max(0, age - 18)          # 18 → 1.00, 75 → ~3.0
    chronic_mult = 1.0 + 0.22 * chronic
    sport_mult = 1.12 if sport else 1.0
    return (
        BASE_RUB
        * age_mult
        * GENDER_MULT[gender]
        * REGIONS[region]
        * PROGRAM_MULT[program]
        * chronic_mult
        * sport_mult
        + FIXED_RUB
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--test-rows", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    rows = []
    for _ in range(args.rows + args.test_rows):
        age = rng.randint(18, 75)
        gender = rng.choice(["м", "ж"])
        region = rng.choices(list(REGIONS), weights=[35, 20, 20, 25])[0]
        program = rng.choices(list(PROGRAM_MULT), weights=[25, 40, 25, 10])[0]
        chronic = min(3, max(0, int(rng.gauss(0.6, 0.9))))
        sport = rng.randint(0, 1)
        noise = 1.0 + rng.uniform(-NOISE, NOISE)
        target = round(premium(age, gender, region, program, chronic, sport) * noise, -1)
        rows.append({
            "age_years": age,
            "gender": gender,
            "region": region,
            "program": program,
            "chronic_count": chronic,
            "sport": sport,
            "premium_rub": target,
        })

    train, test = rows[: args.rows], rows[args.rows:]
    data_dir = ROOT / "data"
    for name, chunk in (("dms_train.csv", train), ("dms_test.csv", test)):
        with open(data_dir / name, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FEATURES + ["premium_rub"])
            writer.writeheader()
            writer.writerows(chunk)
        print(f"OK: data/{name} ({len(chunk)} строк)")


if __name__ == "__main__":
    main()

"""Генератор синтетического датасета КАСКО (Артём, неделя 2).

Факторы по плану команды: стоимость авто, возраст авто, стаж водителя,
регион, противоугонка. Премия считается демо-формулой страховщика +
мультипликативный шум ±8% — датасет полностью синтетический, никаких
реальных ПДн (правило команды и НФТ из docs/tz.md).

Таргет-формула специально «неудобная» (произведение факторов), чтобы
модель не решала задачу в лоб, а честно училась нелинейность.

Запуск:
    python backend/scripts/make_casco_dataset.py [--rows 50000] [--seed 42]
"""
import argparse
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FEATURES = ["price_rub", "car_age_years", "driver_experience_years", "region", "alarm"]

REGIONS = {
    "Москва": 1.25,
    "Санкт-Петербург": 1.15,
    "Екатеринбург": 1.00,
    "Другой регион": 0.90,
}

BASE_RATE = 0.047          # базовый тариф-множитель от стоимости
FIXED_PART_RUB = 2_500     # фиксированная часть премии
NOISE = 0.08               # ± 8% мультипликативный шум


def premium(price: float, car_age: int, exp: int, region: str, alarm: int) -> float:
    age_mult = 1.0 + 0.06 * car_age
    exp_mult = min(1.15, max(0.85, 1.15 - 0.008 * exp))
    region_mult = REGIONS[region]
    alarm_mult = 0.90 if alarm else 1.00
    return price * BASE_RATE * age_mult * exp_mult * region_mult * alarm_mult + FIXED_PART_RUB


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--test-rows", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    rows = []
    for _ in range(args.rows + args.test_rows):
        price = round(rng.uniform(300_000, 3_500_000), -3)
        car_age = rng.randint(0, 12)
        exp = rng.randint(0, 40)
        region = rng.choices(list(REGIONS), weights=[35, 20, 20, 25])[0]
        alarm = rng.randint(0, 1)
        noise = 1.0 + rng.uniform(-NOISE, NOISE)
        target = round(premium(price, car_age, exp, region, alarm) * noise, -1)
        rows.append({
            "price_rub": price,
            "car_age_years": car_age,
            "driver_experience_years": exp,
            "region": region,
            "alarm": alarm,
            "premium_rub": target,
        })

    train, test = rows[: args.rows], rows[args.rows:]
    data_dir = ROOT / "data"
    for name, chunk in (("casco_train.csv", train), ("casco_test.csv", test)):
        with open(data_dir / name, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FEATURES + ["premium_rub"])
            writer.writeheader()
            writer.writerows(chunk)
        print(f"OK: data/{name} ({len(chunk)} строк)")


if __name__ == "__main__":
    main()

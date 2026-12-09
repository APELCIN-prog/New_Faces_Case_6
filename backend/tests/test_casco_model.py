"""Тесты CatBoost-модели цены КАСКО (Артём, неделя 2).

Модель — артефакт для интеграции Тимофея, поэтому тест проверяет и
контракт (фичи, обёртка), и качество (MAPE < 0.10 из метаданных), и
здравый смысл прогноза (адекватная премия для известного авто).
"""
import json
import sys
from pathlib import Path

import joblib
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml.casco_model import CascoModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "data" / "casco_model.joblib"
META_PATH = ROOT / "data" / "casco_model_meta.json"


@pytest.fixture(scope="module")
def model():
    return joblib.load(MODEL_PATH)


def test_model_contract(model):
    assert isinstance(model, CascoModel)
    assert model.features == ["price_rub", "car_age_years", "driver_experience_years", "region", "alarm"]
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert meta["features"] == model.features
    assert meta["dataset"]["synthetic"] is True
    assert meta["usage"].startswith("model = joblib.load")


def test_model_mape_within_goal():
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert meta["metrics"]["mape_test"] < meta["metrics"]["goal_max_mape"]


def test_prediction_is_sane(model):
    df = pd.DataFrame([{
        "price_rub": 1_500_000, "car_age_years": 2,
        "driver_experience_years": 10, "region": "Москва", "alarm": 1,
    }])
    premium = float(model.predict(df)[0])
    # формула генератора: 1.5M * 0.047 * 1.12 * 1.07 * 1.25 * 0.9 + 2500 ≈ 102 000
    assert 60_000 < premium < 160_000


def test_prediction_close_to_generator_formula(model):
    """Против аналитической формулы датасета (без шума) — допуск ±15%."""
    from scripts.make_casco_dataset import premium as formula_premium

    rows = [
        (900_000, 0, 3, "Екатеринбург", 0),
        (2_800_000, 10, 25, "Москва", 1),
    ]
    df = pd.DataFrame(rows, columns=model.features)
    predicted = model.predict(df)
    for (price, age, exp, region, alarm), pred in zip(rows, predicted):
        expected = formula_premium(price, age, exp, region, alarm)
        assert abs(pred - expected) / expected < 0.15

"""Тесты CatBoost-модели цены ДМС (Артём).

Зеркалит tests/test_casco_model.py: контракт обёртки и фичей, качество
(MAPE < 0.10 из метаданных) и здравый смысл прогноза для известного
профиля застрахованного.
"""
import json
import sys
from pathlib import Path

import joblib
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml.dms_model import DmsModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "data" / "dms_model.joblib"
META_PATH = ROOT / "data" / "dms_model_meta.json"


@pytest.fixture(scope="module")
def model():
    return joblib.load(MODEL_PATH)


def test_model_contract(model):
    assert isinstance(model, DmsModel)
    assert model.features == ["age_years", "gender", "region", "program", "chronic_count", "sport"]
    assert set(model.cat_features) == {"gender", "region", "program"}
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert meta["features"] == model.features
    assert meta["dataset"]["synthetic"] is True
    assert meta["usage"].startswith("model = joblib.load")


def test_model_mape_within_goal():
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert meta["metrics"]["mape_test"] < meta["metrics"]["goal_max_mape"]


def test_prediction_is_sane(model):
    df = pd.DataFrame([{
        "age_years": 35, "gender": "ж", "region": "Москва",
        "program": "расширенная", "chronic_count": 0, "sport": 0,
    }])
    premium = float(model.predict(df)[0])
    # формула генератора: 25000 * 1.595 * 1.03 * 1.35 * 1.45 + 3000 ≈ 83 400 ₽
    assert 50_000 < premium < 130_000


def test_prediction_close_to_generator_formula(model):
    """Против аналитической формулы датасета (без шума) — допуск ±15%."""
    from scripts.make_dms_dataset import premium as formula_premium

    rows = [
        (28, "м", "Екатеринбург", "базовая", 0, 0),
        (68, "ж", "Москва", "премиум", 3, 1),
    ]
    df = pd.DataFrame(rows, columns=model.features)
    predicted = model.predict(df)
    for profile, pred in zip(rows, predicted):
        expected = formula_premium(*profile)
        assert abs(pred - expected) / expected < 0.15


# ---------- Эндпоинт /calc/dms (интеграция по образцу КАСКО) ----------


def _client():
    from fastapi.testclient import TestClient

    from app.main import app

    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()
    return TestClient(app)


def test_dms_endpoint_prices_and_verdict():
    client = _client()
    r = client.post("/api/v1/calc/dms", json={
        "age_years": 35, "gender": "ж", "region": "Москва",
        "program": "стандартная", "chronic_count": 0, "sport": False,
        "actual_premium": 999_999,
    })
    assert r.status_code == 200
    body = r.json()
    p = body["prices"]
    assert p["min_price"] < p["typical_price"] < p["max_price"]
    assert 20_000 < p["typical_price"] < 500_000
    assert body["verdict"] == "overpaid"      # премия сильно выше вилки
    assert body["rates"] is None              # ДМС считается моделью, не долей от суммы
    assert "ДМС" in body["note"]


def test_dms_endpoint_validation():
    client = _client()
    bad = {"age_years": 10, "gender": "ж", "region": "Москва", "program": "базовая"}
    r = client.post("/api/v1/calc/dms", json=bad)
    assert r.status_code == 422              # возраст вне 18..75

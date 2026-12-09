"""Калькулятор ОСАГО: золотые значения по тарифам ЦБ (7204-У, КТ с изм. 7349-У).

Ориентир для сверки: онлайн-калькуляторы страховщиков на тех же тарифах.
"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _calc(**overrides):
    payload = {
        "city": "Екатеринбург",
        "horsepower": 106,
        "age": 28,
        "experience": 6,
        "kbm_class": "7",
    }
    payload.update(overrides)
    return client.post("/api/v1/calc/osago", json=payload)


def test_osago_golden_ekaterinburg():
    """ТБ 5032 × КТ 1.64 × КБМ 0.78 × КВС 1.08 × КМ 1.2 = 8342 ₽ (типичная)."""
    r = _calc()
    assert r.status_code == 200
    body = r.json()
    assert body["prices"] == {"min_price": 2319, "typical_price": 8342, "max_price": 14365}
    assert body["coefficients"] == {
        "KT": 1.64, "KBM": 0.78, "KVS": 1.08, "KO": 1.0, "KM": 1.2, "KS": 1.0, "KN": 1.0,
    }


def test_osago_km_boundary():
    assert _calc(horsepower=150).json()["coefficients"]["KM"] == 1.4
    assert _calc(horsepower=151).json()["coefficients"]["KM"] == 1.6


def test_osago_unlimited_replaces_kvs():
    """Без ограничений: КО = 3.16, КВС не применяется; в Москве упирается в потолок."""
    body = _calc(city="Москва", unrestricted=True, kbm_class="4").json()
    assert body["coefficients"]["KO"] == 3.16
    assert body["coefficients"]["KVS"] is None
    ceiling = 3 * 5032 * 1.8  # типичная ТБ 5032, потолок 3 × (ТБ × КТ)
    assert body["prices"]["typical_price"] == round(ceiling)


def test_osago_premium_ceiling():
    """Новичок 18 лет без стажа, класс М, Москва: сырая премия выше потолка 3 × (ТБ × КТ)."""
    body = _calc(city="Москва", age=18, experience=0, kbm_class="M", horsepower=200).json()
    assert body["prices"]["typical_price"] == round(3 * 5032 * 1.8)


def test_osago_violations_raise_ceiling():
    body = _calc(
        city="Москва", age=18, experience=0, kbm_class="M",
        horsepower=200, violations=True,
    ).json()
    assert body["coefficients"]["KN"] == 1.5
    assert body["prices"]["typical_price"] == round(5 * 5032 * 1.8)


def test_osago_season():
    assert _calc(months=6).json()["coefficients"]["KS"] == 0.7
    # сырая премия 8342.27 × 0.7 = 5839.59 → 5840, а не 8342 × 0.7
    assert _calc(months=6).json()["prices"]["typical_price"] == 5840


def test_osago_unknown_city_422():
    r = _calc(city="Ватикан")
    assert r.status_code == 422
    assert "не найден" in r.json()["detail"]


def test_osago_ambiguous_city_422():
    """Благовещенск есть и в Башкортостане, и в Амурской области — просим уточнить."""
    r = _calc(city="Благовещенск")
    assert r.status_code == 422
    assert "нескольких регионах" in r.json()["detail"]


def test_osago_impossible_age_experience_422():
    r = _calc(age=18, experience=15)
    assert r.status_code == 422
    assert "КВС" in r.json()["detail"]


def test_osago_unrestricted_needs_no_driver():
    r = _calc(unrestricted=True)
    assert r.status_code == 200


def test_osago_restricted_needs_driver_422():
    r = client.post(
        "/api/v1/calc/osago",
        json={"city": "Москва", "horsepower": 100},
    )
    assert r.status_code == 422


def test_osago_bad_kbm_class_422():
    r = _calc(kbm_class="99")
    assert r.status_code == 422

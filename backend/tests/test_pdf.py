"""КАСКО-эвристика, отчёт и генератор полиса: золотые значения и демо-цикл.

Цикл «не дай себя надуть»: /policy/generate с завышенной премией →
текст PDF распознаётся → compare_premium даёт вердикт overpaid.
"""
import io

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.main import app
from app.services.calculator import compare_premium, kasko_fair_price

client = TestClient(app)


def _kasko(**overrides):
    payload = {"car_value": 900_000, "franchise": 20_000}
    payload.update(overrides)
    return client.post("/api/v1/calc/kasko", json=payload)


def test_kasko_golden_meridian():
    """900 000 ₽, франшиза 20 000: ставка 5,5% со скидкой за франшизу ~1,1%."""
    body = _kasko().json()
    assert body["prices"] == {"min_price": 35_600, "typical_price": 48_950, "max_price": 62_300}


def test_kasko_no_franchise():
    body = _kasko(franchise=0).json()
    assert body["prices"] == {"min_price": 36_000, "typical_price": 49_500, "max_price": 63_000}


def test_kasko_verdicts():
    fair = kasko_fair_price(900_000, 20_000)
    assert fair["verdict"] is None
    assert kasko_fair_price(900_000, 20_000, actual_premium=70_000)["verdict"] == "overpaid"
    assert kasko_fair_price(900_000, 20_000, actual_premium=48_500)["verdict"] == "market"
    assert kasko_fair_price(900_000, 20_000, actual_premium=25_000)["verdict"] == "suspiciously_cheap"


def test_kasko_validation_422():
    assert _kasko(car_value=100).status_code == 422
    assert client.post("/api/v1/calc/kasko", json={"car_value": 0}).status_code == 422


def test_kasko_catboost_model():
    """Модельный путь: предикт близок к формуле генератора датасета (MAPE ~4%)."""
    body = _kasko(
        car_age_years=3, driver_experience_years=10,
        region="Екатеринбург", alarm=True, actual_premium=70_000,
    ).json()
    # генератор: 900000*0.047*1.18*1.07*0.90 + 2500 = 50567, франшиза -1.1%
    assert abs(body["prices"]["typical_price"] - 50_055) / 50_055 < 0.06
    assert body["rates"] is None
    assert "CatBoost" in body["note"]
    assert body["verdict"] == "overpaid"


def test_compare_premium_overpaid():
    text = (
        "Страховая сумма: 900 000 (девятьсот тысяч) рублей. "
        "Безусловная франшиза — 20 000 рублей по каждому страховому случаю. "
        "Страховая премия: 70 000 рублей."
    )
    cmp = compare_premium(text)
    assert cmp["found"] is True
    assert cmp["premium"] == 70_000 and cmp["car_value"] == 900_000
    assert cmp["verdict"] == "overpaid"


def test_compare_premium_osago_reference():
    """ОСАГО: премия сравнивается с опорным профилем ЦБ (типовой город/класс/возраст)."""
    text = "Полис ОСАГО. Страховая премия: 8 894 (восемь тысяч) рубля 88 копеек."
    cmp = compare_premium(text)
    assert cmp["found"] is True
    assert cmp["premium"] == 8894
    assert cmp["fair_prices"]["typical_price"] == 8166
    assert cmp["verdict"] == "market" and cmp["ratio"] == 1.09
    assert "типовым профилем" in cmp["note"]


def test_compare_premium_osago_overpaid():
    cmp = compare_premium("Полис ОСАГО. Страховая премия: 30 000 рублей.")
    assert cmp["found"] is True and cmp["verdict"] == "overpaid"


def test_compare_premium_osago_no_premium():
    cmp = compare_premium("Полис ОСАГО без указания премии в реквизитах " + "текст " * 20)
    assert cmp["found"] is False
    assert "премия" in cmp["note"].lower()


def test_compare_premium_not_found():
    cmp = compare_premium("Простой договор без указания премии и суммы в реквизитах " + "текст " * 20)
    assert cmp["found"] is False


def test_generate_then_audit_cycle():
    """Демо-цикл: генерируем полис с переплатой → PDF читается → вердикт overpaid."""
    r = client.post(
        "/api/v1/policy/generate",
        json={"car_value": 900_000, "premium": 95_000, "franchise": 20_000},
    )
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")

    parsed = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
    cmp = compare_premium(parsed)
    assert cmp["found"] is True
    assert cmp["premium"] == 95_000
    assert cmp["verdict"] == "overpaid"


def test_policy_report_pdf():
    sample = client.get("/api/v1/policy/sample", params={"policy": "meridian"}).json()["text"]
    r = client.post("/api/v1/policy/report", json={"text": sample})
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")
    assert r.headers["content-type"] == "application/pdf"

    parsed = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "СТРАХОВОЙ РАЗБОР" in parsed
    assert "СИМУЛЯЦИЯ" in parsed
    assert "ДЫРЫ ПРОТИВ БАЗЫ ПРАВИЛ" in parsed


def test_policy_report_has_requisites_meridian():
    """Реквизиты из прозы договора: СК «Меридиан» и Смирнов — в шапке отчёта."""
    sample = client.get("/api/v1/policy/sample", params={"policy": "meridian"}).json()["text"]
    r = client.post("/api/v1/policy/report", json={"text": sample})
    parsed = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Страховщик" in parsed and "СК «Меридиан»" in parsed
    assert "Страхователь" in parsed and "Смирнов Пётр Андреевич" in parsed


def test_policy_report_has_requisites_series_and_period():
    """РВСК: серия ЕЕЕ № 0000000000 и период страхования попадают в шапку."""
    from pathlib import Path

    rvsk = Path(__file__).resolve().parents[2] / "data" / "sample_policy_osago_rvsk.txt"
    r = client.post("/api/v1/policy/report", json={"text": rvsk.read_text(encoding="utf-8")})
    parsed = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "ЕЕЕ № 0000000000" in parsed
    assert "Степанов Олег Николаевич" in parsed
    assert "12.01.2017" in parsed


def test_policy_report_short_text_422():
    r = client.post("/api/v1/policy/report", json={"text": "слишком коротко"})
    assert r.status_code == 422


def test_policy_report_no_ruble_sign():
    """₽ нет в глифах шрифтов PDF (пустые квадраты) — в отчёте должно быть «руб.»."""
    sample = client.get("/api/v1/policy/sample", params={"policy": "strakhgarant"}).json()["text"]
    r = client.post("/api/v1/policy/report", json={"text": sample})
    assert r.status_code == 200
    parsed = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "₽" not in parsed
    assert "руб." in parsed

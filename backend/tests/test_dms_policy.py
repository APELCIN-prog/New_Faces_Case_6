"""Тесты ДМС-полисов (Артём): разбор, аудит и сравнение на паре МедГарант/МедЛайн.

Зеркалит подход КАСКО-полисов: категории extractor'а + эталон base_rules["dms"]
+ сравнение по продуктам.
"""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DMS_FULL = (ROOT / "data" / "sample_policy_dms_full.txt").read_text(encoding="utf-8")
DMS_CHEAP = (ROOT / "data" / "sample_policy_dms_economy.txt").read_text(encoding="utf-8")

client = TestClient(app)


def _reset_limiter():
    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()


def test_sample_endpoint_dms():
    for policy_id, marker in (("medgarant", "МедГарант"), ("medline", "МедЛайн")):
        r = client.get(f"/api/v1/policy/sample?policy={policy_id}")
        assert r.status_code == 200
        assert marker in r.json()["text"]


def test_analyze_dms_full():
    _reset_limiter()
    r = client.post("/api/v1/policy/analyze", json={"text": DMS_FULL})
    assert r.status_code == 200
    body = r.json()
    coverage = {c["category"] for c in body["coverage"]}
    # полный ДМС покрывает все 8 эталонных пунктов
    assert coverage == {
        "outpatient", "inpatient", "emergency", "diagnostics", "dental",
        "home_visit", "prophylaxis", "optics",
    }
    exclusion_cats = {e["category"] for e in body["exclusions"]}
    assert "preexisting" in exclusion_cats
    for e in body["exclusions"]:
        assert e["human"]  # «перевод на человеческий» не пустой


def test_analyze_dms_economy():
    _reset_limiter()
    r = client.post("/api/v1/policy/analyze", json={"text": DMS_CHEAP})
    assert r.status_code == 200
    body = r.json()
    coverage = {c["category"] for c in body["coverage"]}
    assert coverage == {"outpatient"}  # эконом: только амбулатория
    exclusion_cats = {e["category"] for e in body["exclusions"]}
    # стационар, стоматология и диагностика не просто отсутствуют — прямо исключены
    assert {"inpatient", "dental", "diagnostics", "preexisting"} <= exclusion_cats


def test_simulate_dms_events():
    """«Что если» для ДМС — медицинские события, не ДТП."""
    from app.services.simulator import simulate

    results = {s["event_key"]: s["verdict"] for s in simulate(DMS_FULL)}
    assert set(results) == {"flu_visit", "appendicitis", "toothache", "ambulance_call", "mrt_scan"}
    assert all(v == "paid" for v in results.values())  # полный: всё покрыто

    eco = {s["event_key"]: s["verdict"] for s in simulate(DMS_CHEAP)}
    assert eco["flu_visit"] == "paid"                                  # амбулатория покрыта
    assert eco["appendicitis"] == "denied"                             # стационар исключён
    assert eco["toothache"] == "denied"                                # стоматология исключена
    assert eco["ambulance_call"] == "hole"                             # скорая не упомянута
    assert eco["mrt_scan"] == "denied"                                 # диагностика исключена

    # КАСКО-полисы по-прежнему получают автомобильные события
    casco = (ROOT / "data" / "sample_policy_full.txt").read_text(encoding="utf-8")
    casco_keys = {s["event_key"] for s in simulate(casco)}
    assert "crash_at_fault" in casco_keys and "flu_visit" not in casco_keys


def test_audit_dms():
    _reset_limiter()
    r_full = client.post("/api/v1/policy/audit", json={"text": DMS_FULL})
    assert r_full.status_code == 200
    assert r_full.json()["missing_coverage"] == []  # полный ДМС: дыр нет

    _reset_limiter()
    r_cheap = client.post("/api/v1/policy/audit", json={"text": DMS_CHEAP})
    assert r_cheap.status_code == 200
    missing = {m["category"] for m in r_cheap.json()["missing_coverage"]}
    # эконом: 7 из 8 эталонных пунктов не покрыты (стационар/стоматология/диагностика к тому же прямо исключены)
    assert missing == {
        "inpatient", "emergency", "diagnostics", "dental",
        "home_visit", "prophylaxis", "optics",
    }


def test_compare_dms_full_vs_economy():
    _reset_limiter()
    r = client.post("/api/v1/policy/compare", json={
        "text_a": DMS_FULL, "text_b": DMS_CHEAP,
        "label_a": "МедГарант (Комфорт)", "label_b": "МедЛайн (Эконом)",
    })
    assert r.status_code == 200
    body = r.json()
    by_cat = {item["category"]: item for item in body["categories"]}

    assert by_cat["outpatient"]["winner"] == "equal"          # амбулатория у обоих
    assert by_cat["inpatient"]["policy_a_status"] == "covered"
    assert by_cat["inpatient"]["policy_b_status"] == "excluded"
    assert by_cat["inpatient"]["winner"] == "a"
    assert by_cat["dental"]["winner"] == "a"
    assert by_cat["diagnostics"]["winner"] == "a"
    # скорая: в полном покрыта, в экономе не указана («дыра»)
    assert by_cat["emergency"]["policy_a_status"] == "covered"
    assert by_cat["emergency"]["policy_b_status"] == "missing"

    assert len(body["b_worse_in"]) >= 4
    # честный нюанс: у полного полиса больше прочих мелких оговорок
    # (косметология, санаторий) — сравнение это показывает, а не прячет
    assert len(body["a_worse_in"]) == 1


def test_casco_extraction_not_affected_by_dms_categories():
    """Новые медкатегории не должны ломать разбор КАСКО-полисов."""
    from app.services.extractor import extract_coverage, extract_exclusions

    casco = (ROOT / "data" / "sample_policy_full.txt").read_text(encoding="utf-8")
    coverage = {c["category"] for c in extract_coverage(casco)}
    assert coverage == {"damage", "theft", "glass", "tow", "assistance"}
    exclusion_cats = {e["category"] for e in extract_exclusions(casco)}
    assert {"alcohol", "offroad", "unofficial_repair", "terror"} <= exclusion_cats


# ---------- Кастомный вопрос по ДМС-полису (rules-режим) ----------


def _ask(question: str, text: str):
    _reset_limiter()
    r = client.post("/api/v1/policy/simulate", json={"text": text, "question": question})
    assert r.status_code == 200
    return r.json()[0]


def test_custom_question_dms_medgarant():
    """Полный ДМС: типовые медицинские вопросы получают осмысленные вердикты, не «неясно»."""
    assert _ask("заболел гриппом, нужен приём терапевта", DMS_FULL)["verdict"] == "paid"
    assert _ask("аппендицит, нужна операция и госпитализация", DMS_FULL)["verdict"] == "paid"
    assert _ask("разболелся зуб, нужен стоматолог", DMS_FULL)["verdict"] == "paid"
    assert _ask("врач назначил МРТ-обследование", DMS_FULL)["verdict"] == "paid"
    # хроника до договора — прямое исключение
    ans = _ask("у меня хроническая болезнь, была до покупки полиса", DMS_FULL)
    assert ans["verdict"] == "denied"
    assert ans["quote"]


def test_custom_question_dms_medline():
    """Эконом ДМС: стоматология и стационар — отказ, скорая — «дыра»."""
    assert _ask("разболелся зуб, нужен стоматолог", DMS_CHEAP)["verdict"] == "denied"
    assert _ask("нужна госпитализация и операция", DMS_CHEAP)["verdict"] == "denied"
    assert _ask("вызову врача на дом", DMS_CHEAP)["verdict"] == "hole"
    assert _ask("придётся вызывать скорую помощь", DMS_CHEAP)["verdict"] == "hole"


def test_custom_question_car_topic_on_dms_policy_is_out_of_scope():
    ans = _ask("я поцарапал машину о бордюр", DMS_FULL)
    assert ans["verdict"] == "hole"
    assert "не относится к этому полису" in ans["reason"]
    assert "ДМС" in ans["reason"]


def test_compare_mixed_products_is_rejected():
    """Сравнивать КАСКО с ДМС нельзя: понятная ошибка 422."""
    casco = (ROOT / "data" / "sample_policy_full.txt").read_text(encoding="utf-8")
    _reset_limiter()
    r = client.post("/api/v1/policy/compare", json={"text_a": casco, "text_b": DMS_FULL})
    assert r.status_code == 422
    assert "разных видов" in r.json()["detail"]
    assert "КАСКО" in r.json()["detail"] and "ДМС" in r.json()["detail"]

"""Тесты ОСАГО-полиса «СК Меридиан» (Артём): разбор, аудит, события, вопрос."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OSAGO = (ROOT / "data" / "sample_policy_osago.txt").read_text(encoding="utf-8")

client = TestClient(app)


def _reset_limiter():
    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()


def test_osago_policy_file_exists():
    """Полис лежит в data/ (на сайт не добавлен — только файл и PDF-бланк)."""
    assert "ОСАГО" in OSAGO and "Меридиан" in OSAGO


def test_analyze_osago():
    _reset_limiter()
    r = client.post("/api/v1/policy/analyze", json={"text": OSAGO})
    assert r.status_code == 200
    body = r.json()
    coverage = {c["category"] for c in body["coverage"]}
    assert coverage == {"third_party_liability", "europe_protocol"}
    exclusion_cats = {e["category"] for e in body["exclusions"]}
    # своя машина, гонки, алкоголь — исключены; моральный вред — прочее ограничение
    assert {"damage", "offroad", "alcohol", "other"} == exclusion_cats


def test_audit_osago():
    _reset_limiter()
    r = client.post("/api/v1/policy/audit", json={"text": OSAGO})
    assert r.status_code == 200
    assert r.json()["missing_coverage"] == []  # оба эталонных пункта покрыты


def test_simulate_osago_events():
    """«Что если» для ОСАГО — ответственность, не ремонт своей машины."""
    from app.services.simulator import simulate

    results = {s["event_key"]: s["verdict"] for s in simulate(OSAGO)}
    assert set(results) == {"crash_liability", "injury_liability", "euro_protocol_case", "drunk_liability", "own_damage"}
    assert results["crash_liability"] == "paid"        # вред чужому авто — выплата потерпевшему
    assert results["injury_liability"] == "paid"       # вред здоровью потерпевшего
    assert results["euro_protocol_case"] == "paid"      # европротокол
    assert results["drunk_liability"] == "denied"       # регресс за опьянение
    assert results["own_damage"] == "denied"            # своя машина не объект ОСАГО


def test_custom_question_osago():
    _reset_limiter()
    r = client.post("/api/v1/policy/simulate", json={"text": OSAGO, "question": "я виновник дтп, пострадала чужая машина"})
    assert r.status_code == 200
    ans = r.json()[0]
    assert ans["verdict"] == "paid"
    assert ans["quote"]


def test_casco_and_dms_unaffected_by_osago_categories():
    from app.services.extractor import extract_coverage

    casco = (ROOT / "data" / "sample_policy_full.txt").read_text(encoding="utf-8")
    assert {c["category"] for c in extract_coverage(casco)} == {"damage", "theft", "glass", "tow", "assistance"}
    dms = (ROOT / "data" / "sample_policy_dms_full.txt").read_text(encoding="utf-8")
    assert "third_party_liability" not in {c["category"] for c in extract_coverage(dms)}

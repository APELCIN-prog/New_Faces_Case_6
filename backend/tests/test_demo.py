"""pytest-самотест демо (слайд кейса: «Самотест: свои и публичные полисы»)."""
import json
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app

DATA = Path(__file__).resolve().parents[2] / "data"
SAMPLE = (DATA / "sample_policy.txt").read_text(encoding="utf-8")

client = TestClient(app)

FULL = (DATA / "sample_policy_full.txt").read_text(encoding="utf-8")


def test_sample_endpoint():
    r = client.get("/api/v1/policy/sample")
    assert r.status_code == 200
    assert "СтрахГарант" in r.json()["text"]


def test_full_policy_simulation():
    sim = client.post("/api/v1/policy/simulate", json={"text": FULL}).json()
    verdicts = {res["event_key"]: res["verdict"] for res in sim}
    assert verdicts["crash_at_fault"] == "paid"
    assert verdicts["glass_no_crash"] == "paid"     # в полном полисе стёкла покрыты
    assert verdicts["drunk_crash"] == "denied"
    assert verdicts["nature"] == "hole"             # про стихию — ни слова: «дыра»


def test_full_policy_audit():
    audit = client.post("/api/v1/policy/audit", json={"text": FULL}).json()
    missing = {m["category"] for m in audit["missing_coverage"]}
    assert missing == {"nature"}                    # единственная «дыра»


def test_health():
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_analyze_finds_exclusions():
    r = client.post("/api/v1/policy/analyze", json={"text": SAMPLE})
    assert r.status_code == 200
    body = r.json()
    categories = {e["category"] for e in body["exclusions"]}
    assert {"alcohol", "glass", "offroad", "unofficial_repair"} <= categories
    assert body["extraction_mode"] == "rules"
    for e in body["exclusions"]:
        assert e["human"]  # «перевод на человеческий» не пустой


def test_simulate_five_events():
    r = client.post("/api/v1/policy/simulate", json={"text": SAMPLE})
    assert r.status_code == 200
    results = r.json()
    assert len(results) == 5
    verdicts = {res["event_key"]: res["verdict"] for res in results}
    assert verdicts["crash_at_fault"] == "paid"    # ДТП покрыто
    assert verdicts["theft"] == "paid"             # угон покрыт
    assert verdicts["drunk_crash"] == "denied"     # алкоголь — исключение
    assert verdicts["glass_no_crash"] == "denied"  # стёкла — исключение
    assert verdicts["nature"] == "hole"            # нет ни покрытия, ни исключения


def test_audit_finds_holes():
    r = client.post("/api/v1/policy/audit", json={"text": SAMPLE})
    assert r.status_code == 200
    missing = {m["category"] for m in r.json()["missing_coverage"]}
    assert "glass" in missing       # стекла исключены, а не покрыты
    assert "tow" in missing         # эвакуации нет вообще
    assert "assistance" in missing


def test_osago_ok():
    r = client.post("/api/v1/calculator/osago", json={
        "age": 30, "experience_years": 10, "region": "Москва",
        "power_hp": 100, "accident_free_years": 3,
        "make": "Lada", "plate": "А123ВС77", "sts_number": "7700123456789",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["total"] > 0
    assert body["breakdown"]["kbm"] == 0.85


def test_osago_age_rule_is_strict_in_demo():
    r = client.post("/api/v1/calculator/osago", json={
        "age": 16, "experience_years": 0, "region": "Москва",
        "power_hp": 60, "make": "Lada", "plate": "А123ВС77", "sts_number": "7700123456789",
    })
    assert r.status_code == 400
    assert "18" in r.json()["detail"]  # продуктовое сообщение без дев-подсказок


def test_osago_requires_make_plate_sts():
    base = {"age": 30, "experience_years": 5, "region": "Москва", "power_hp": 100}
    for missing_field in ("make", "plate", "sts_number"):
        payload = {k: v for k, v in base.items()}
        payload[missing_field] = None
        r = client.post("/api/v1/calculator/osago", json=payload)
        assert r.status_code == 400, missing_field
        assert r.json()["detail"]  # внятное продуктовое сообщение, без 500


def test_casco_is_planned_stub():
    r = client.post("/api/v1/calculator/casco")
    assert r.status_code == 501
    assert r.json()["planned"] is True


def test_roadmap_features_endpoint():
    r = client.get("/api/v1/calculator/features")
    assert r.status_code == 200
    ids = {f["id"] for f in r.json()}
    assert ids == {"casco_ml", "unknown_vehicle", "osago_16", "no_sts"}


# ---------- GigaChat (LLM-путь анализа) ----------

class FakeGigaChat:
    """Подменяет реальный клиент в тестах: возвращает готовый JSON модели."""
    enabled = True

    def chat(self, system, user, temperature=0.2):
        return "```json\n" + json.dumps({
            "coverage": [{"category": "damage", "title": "Ремонт после ДТП"}],
            "exclusions": [
                {"original": "Опьянение водителя", "category": "alcohol",
                 "human": "За рулём выпивший — в выплате откажут."},
                {"original": "Странный пункт", "category": "неизвестная_категория",
                 "human": ""},
            ],
        }, ensure_ascii=False) + "\n```"


def test_llm_extract_parses_and_clamps():
    from app.services.llm_extract import extract_with_llm

    result = extract_with_llm("текст полиса", client=FakeGigaChat())
    assert {c["category"] for c in result["coverage"]} == {"damage"}
    assert len(result["exclusions"]) == 2
    assert result["exclusions"][0]["human"] == "За рулём выпивший — в выплате откажут."
    # неизвестная категория клэмпится в other, пустой human — шаблонный перевод
    assert result["exclusions"][1]["category"] == "other"
    assert result["exclusions"][1]["human"]


def test_analyze_falls_back_when_gigachat_fails(monkeypatch):
    from app.services import gigachat as gigachat_module

    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(gigachat_module.gigachat, "chat", lambda *a, **kw: (_ for _ in ()).throw(
        gigachat_module.GigaChatError("HTTP 503")))
    r = client.post("/api/v1/policy/analyze", json={"text": SAMPLE})
    assert r.status_code == 200
    body = r.json()
    assert body["extraction_mode"] == "rules"
    assert "фолбэк" in body["note"]

"""pytest-самотест демо (слайд кейса: «Самотест: свои и публичные полисы»)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SAMPLE = (DATA / "sample_policy.txt").read_text(encoding="utf-8")

client = TestClient(app)

FULL = (DATA / "sample_policy_full.txt").read_text(encoding="utf-8")
CHEAP = (DATA / "sample_policy_cheap.txt").read_text(encoding="utf-8")


def test_sample_endpoint():
    r = client.get("/api/v1/policy/sample")
    assert r.status_code == 200
    assert "СтрахГарант" in r.json()["text"]


def test_sample_endpoint_cheap_and_404():
    r = client.get("/api/v1/policy/sample?policy=meridian")
    assert r.status_code == 200
    assert "Меридиан" in r.json()["text"]
    r404 = client.get("/api/v1/policy/sample?policy=unknown")
    assert r404.status_code == 404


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


def test_cheap_policy_simulation():
    """Эконом-полис «Меридиан»: стихия исключена, стёкла исключены, угон покрыт."""
    sim = client.post("/api/v1/policy/simulate", json={"text": CHEAP}).json()
    verdicts = {res["event_key"]: res["verdict"] for res in sim}
    assert verdicts["crash_at_fault"] == "paid"
    assert verdicts["theft"] == "paid"
    assert verdicts["nature"] == "denied"
    assert verdicts["drunk_crash"] == "denied"
    assert verdicts["glass_no_crash"] == "denied"


def test_cheap_policy_audit():
    audit = client.post("/api/v1/policy/audit", json={"text": CHEAP}).json()
    missing = {m["category"] for m in audit["missing_coverage"]}
    assert missing == {"nature", "glass", "tow", "assistance"}  # эконом = 4 «дыры»


@pytest.mark.parametrize("filename,mime", [
    ("policy.pdf", "application/pdf"),
    ("policy.txt", "application/octet-stream"),
])
def test_pdf_upload_full_pipeline(filename, mime):
    """PDF-бланк «СК Меридиан» → распознавание → полный разбор (как в демо)."""
    pdf_path = DATA / "policy_meridian.pdf"
    if not pdf_path.exists():  # генерируется scripts/make_policy_pdf.py
        import subprocess, sys
        subprocess.run([sys.executable, str(ROOT / "backend" / "scripts" / "make_policy_pdf.py")], check=True)
    pdf_bytes = pdf_path.read_bytes()

    r = client.post("/api/v1/policy/parse", files={"file": (filename, pdf_bytes, mime)})
    assert r.status_code == 200
    body = r.json()
    assert body["chars"] > 5000
    assert "Меридиан" in body["text"]

    # тот же полис, что в txt: результаты разбора должны совпасть
    text = body["text"]
    sim = client.post("/api/v1/policy/simulate", json={"text": text}).json()
    verdicts = {res["event_key"]: res["verdict"] for res in sim}
    assert verdicts["crash_at_fault"] == "paid"
    assert verdicts["theft"] == "paid"
    assert verdicts["nature"] == "denied"
    assert verdicts["drunk_crash"] == "denied"
    assert verdicts["glass_no_crash"] == "denied"

    audit = client.post("/api/v1/policy/audit", json={"text": text}).json()
    missing = {m["category"] for m in audit["missing_coverage"]}
    assert missing == {"nature", "glass", "tow", "assistance"}


def test_parse_rate_limit_returns_429():
    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()
    try:
        for _ in range(30):
            response = client.post("/api/v1/policy/parse", data={"text": SAMPLE})
            assert response.status_code == 200
        response = client.post("/api/v1/policy/parse", data={"text": SAMPLE})
        assert response.status_code == 429
        assert client.get("/api/v1/health").status_code == 200
    finally:
        if limiter is not None:
            limiter.reset()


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


def test_simulate_and_audit_use_llm_extraction_when_enabled(monkeypatch):
    from app.services import gigachat as gigachat_module

    llm_payload = json.dumps(
        {
            "coverage": [{"category": "nature", "title": "Стихийные бедствия"}],
            "exclusions": [
                {
                    "original": "Хищение исключено дополнительным соглашением",
                    "category": "theft",
                    "human": "При угоне выплаты не будет.",
                }
            ],
        },
        ensure_ascii=False,
    )
    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(gigachat_module.gigachat, "chat", lambda *a, **kw: llm_payload)

    sim_resp = client.post("/api/v1/policy/simulate", json={"text": SAMPLE})
    assert sim_resp.status_code == 200
    verdicts = {res["event_key"]: res["verdict"] for res in sim_resp.json()}
    assert verdicts["nature"] == "paid"
    assert verdicts["theft"] == "denied"

    audit_resp = client.post("/api/v1/policy/audit", json={"text": SAMPLE})
    assert audit_resp.status_code == 200
    missing = {m["category"] for m in audit_resp.json()["missing_coverage"]}
    assert "nature" not in missing
    assert "damage" in missing


def test_simulate_and_audit_fall_back_when_gigachat_fails(monkeypatch):
    from app.services import gigachat as gigachat_module

    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: (_ for _ in ()).throw(gigachat_module.GigaChatError("HTTP 503")),
    )

    sim_resp = client.post("/api/v1/policy/simulate", json={"text": SAMPLE})
    assert sim_resp.status_code == 200
    verdicts = {res["event_key"]: res["verdict"] for res in sim_resp.json()}
    assert verdicts["crash_at_fault"] == "paid"
    assert verdicts["nature"] == "hole"

    audit_resp = client.post("/api/v1/policy/audit", json={"text": SAMPLE})
    assert audit_resp.status_code == 200
    missing = {m["category"] for m in audit_resp.json()["missing_coverage"]}
    assert "tow" in missing


def test_json_endpoints_enforce_200k_limit_and_non_blank_text():
    too_long = "А" * 200_001
    for path in ("/api/v1/policy/analyze", "/api/v1/policy/simulate", "/api/v1/policy/audit"):
        r_long = client.post(path, json={"text": too_long})
        assert r_long.status_code == 422

        r_blank = client.post(path, json={"text": " " * 35})
        assert r_blank.status_code == 422


def test_simulate_rejects_unknown_event_key():
    r = client.post(
        "/api/v1/policy/simulate",
        json={"text": SAMPLE, "event_key": "meteorite_strike"},
    )
    assert r.status_code == 422


def test_dotenv_loader_populates_missing_vars_without_overriding(tmp_path, monkeypatch):
    import os
    from app.config import _load_dotenv

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nTEST_GIGACHAT_DUMMY='from_dotenv'\nTEST_EXISTING_VAR=from_dotenv\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("TEST_GIGACHAT_DUMMY", raising=False)
    monkeypatch.setenv("TEST_EXISTING_VAR", "from_os")

    _load_dotenv(env_file)

    assert os.environ["TEST_GIGACHAT_DUMMY"] == "from_dotenv"
    assert os.environ["TEST_EXISTING_VAR"] == "from_os"




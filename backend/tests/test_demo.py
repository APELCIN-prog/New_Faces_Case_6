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


# ---------- Сравнение полисов (/api/v1/policy/compare) ----------


def test_compare_full_vs_cheap_policies():
    r = client.post(
        "/api/v1/policy/compare",
        json={
            "text_a": FULL,
            "text_b": CHEAP,
            "label_a": "СтрахГарант (Полный)",
            "label_b": "Меридиан (Эконом)",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["extraction_mode"] == "rules"
    assert body["label_a"] == "СтрахГарант (Полный)"
    assert body["label_b"] == "Меридиан (Эконом)"

    by_cat = {item["category"]: item for item in body["categories"]}
    # В обоих полисах покрыты ДТП и угон
    assert by_cat["damage"]["winner"] == "equal"
    assert by_cat["damage"]["policy_a_status"] == "covered"
    assert by_cat["damage"]["policy_b_status"] == "covered"
    assert by_cat["theft"]["winner"] == "equal"

    # Стёкла и эвакуация в полном покрыты, в экономе явно исключены
    for cat in ("glass", "tow"):
        assert by_cat[cat]["policy_a_status"] == "covered"
        assert by_cat[cat]["policy_b_status"] == "excluded"
        assert by_cat[cat]["winner"] == "a"

    # Ассистанс в полном покрыт, в экономе отсутствует («дыра»)
    assert by_cat["assistance"]["policy_a_status"] == "covered"
    assert by_cat["assistance"]["policy_b_status"] == "missing"
    assert by_cat["assistance"]["winner"] == "a"

    # Стихия: в полном не упомянута («дыра»), в экономе прямо исключена
    assert by_cat["nature"]["policy_a_status"] == "missing"
    assert by_cat["nature"]["policy_b_status"] == "excluded"
    assert by_cat["nature"]["winner"] == "a"

    assert len(body["b_worse_in"]) >= 4
    assert body["a_worse_in"] == []
    assert "СтрахГарант (Полный)" in body["summary"]


def test_compare_identical_policies_returns_equal():
    r = client.post(
        "/api/v1/policy/compare",
        json={"text_a": FULL, "text_b": FULL},
    )
    assert r.status_code == 200
    body = r.json()
    assert all(item["winner"] == "equal" for item in body["categories"])
    assert body["a_worse_in"] == []
    assert body["b_worse_in"] == []


def test_compare_validation_rejects_short_or_oversized_texts():
    r_short = client.post(
        "/api/v1/policy/compare",
        json={"text_a": "коротко", "text_b": FULL},
    )
    assert r_short.status_code == 422

    r_blank = client.post(
        "/api/v1/policy/compare",
        json={"text_a": FULL, "text_b": " " * 30},
    )
    assert r_blank.status_code == 422

    r_long = client.post(
        "/api/v1/policy/compare",
        json={"text_a": "А" * 200_001, "text_b": FULL},
    )
    assert r_long.status_code == 422


def test_compare_uses_llm_and_falls_back_on_error(monkeypatch):
    from app.services import gigachat as gigachat_module

    responses = iter(
        [
            json.dumps(
                {
                    "coverage": [
                        {"category": "damage", "title": "ДТП"},
                        {"category": "nature", "title": "Стихия"},
                    ],
                    "exclusions": [],
                },
                ensure_ascii=False,
            ),
            json.dumps(
                {
                    "coverage": [{"category": "damage", "title": "ДТП"}],
                    "exclusions": [
                        {
                            "original": "Стихийные бедствия не покрываются",
                            "category": "nature",
                            "human": "Град и наводнение за ваш счёт.",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
        ]
    )
    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(gigachat_module.gigachat, "chat", lambda *a, **kw: next(responses))

    r_ok = client.post("/api/v1/policy/compare", json={"text_a": FULL, "text_b": CHEAP})
    assert r_ok.status_code == 200
    body_ok = r_ok.json()
    assert body_ok["extraction_mode"] == "llm"
    by_cat = {item["category"]: item for item in body_ok["categories"]}
    assert by_cat["nature"]["winner"] == "a"

    # Сбой GigaChat → детерминированный rule-based фолбэк с кодом 200 и полем note
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: (_ for _ in ()).throw(gigachat_module.GigaChatError("timeout")),
    )
    r_fb = client.post("/api/v1/policy/compare", json={"text_a": FULL, "text_b": CHEAP})
    assert r_fb.status_code == 200
    body_fb = r_fb.json()
    assert body_fb["extraction_mode"] == "rules"
    assert "фолбэк" in body_fb["note"]


# ---------- Скелет RAG на ChromaDB ----------


def test_rag_load_raw_rule_chunks_matches_schema():
    from app.services.rag_store import RULES_RAW_DIR, load_raw_rule_chunks

    chunks = load_raw_rule_chunks(RULES_RAW_DIR)
    assert len(chunks) >= 15
    products = {c["product"] for c in chunks}
    assert products == {"ОСАГО", "КАСКО", "ДМС"}

    required_keys = {"product", "раздел", "лимит", "текст", "источник"}
    for chunk in chunks:
        assert required_keys <= set(chunk.keys())
        assert chunk["product"] in {"ОСАГО", "КАСКО", "ДМС"}
        assert chunk["раздел"]
        assert chunk["текст"]
        assert chunk["источник"]
        assert chunk["url"].startswith("https://")

    # Проверяем извлечение лимита срока («20 рабочих дней» в правилах КАСКО РГС № 171)
    assert any("20 рабочих дней" in c["лимит"] for c in chunks)


def test_rag_chromadb_index_and_filtered_query(tmp_path):
    from app.services.rag_store import RULES_RAW_DIR, RulesRAGStore

    chroma_dir = tmp_path / "chroma_test"
    store = RulesRAGStore(persist_dir=chroma_dir, collection_name="test_insurance_rules")
    indexed = store.index_directory(RULES_RAW_DIR)
    assert indexed >= 15
    assert store.count() == indexed

    # Повторная индексация идемпотентна (upsert не плодит дубли)
    store.index_directory(RULES_RAW_DIR)
    assert store.count() == indexed

    casco_hits = store.query("безусловная франшиза и сколы стекла", product="casco", n_results=3)
    assert len(casco_hits) >= 1
    assert all(h["product"] == "КАСКО" for h in casco_hits)
    assert any("франшиз" in h["текст"].lower() or "скол" in h["текст"].lower() for h in casco_hits)

    osago_hits = store.query("оформление ДТП без полиции европротокол", product="ОСАГО", n_results=3)
    assert len(osago_hits) >= 1
    assert all(h["product"] == "ОСАГО" for h in osago_hits)
    assert any("полици" in h["текст"].lower() or "европротокол" in h["текст"].lower() for h in osago_hits)


def test_index_rules_cli_script(tmp_path, capsys):
    from scripts.index_rules import main as index_rules_main

    target_dir = tmp_path / "cli_chroma"
    rc = index_rules_main(["--persist-dir", str(target_dir)])
    assert rc == 0
    captured = capsys.readouterr()
    assert "Проиндексировано" in captured.out
    assert "КАСКО" in captured.out
    assert "ОСАГО" in captured.out
    assert "ДМС" in captured.out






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


# ---------- Оценка полиса 1–10 (/api/v1/policy/score) ----------


def test_score_good_warning_and_bad_bands():
    # 1) Полный полис «СтрахГарант» → 8..10 («берите», good)
    r_full = client.post("/api/v1/policy/score", json={"text": FULL})
    assert r_full.status_code == 200
    b_full = r_full.json()
    assert 8 <= b_full["score"] <= 10
    assert b_full["level"] == "good"
    assert b_full["verdict"] == "берите"
    assert b_full["breakdown"]["coverage_penalty"] == 2  # только стихия
    assert b_full["breakdown"]["exclusions_penalty"] == 0
    assert b_full["breakdown"]["price_penalty"] == 0
    assert any(d["category"] == "nature" and d["points"] == -2 for d in b_full["deductions"])

    # 2) Тот же полный полис, но с завышенной премией (1 500 000 ₽, франшиза 10 000 ₽, премия 115 000 ₽) → 5..7 («есть риски»)
    # Премия уже вшита в сэмпл (82 500) — заменяем её, дописывание в конец не сработает: регэксп берёт первую.
    overpaid_full = FULL.replace("82 500", "115 000")
    r_warn = client.post("/api/v1/policy/score", json={"text": overpaid_full})
    assert r_warn.status_code == 200
    b_warn = r_warn.json()
    assert 5 <= b_warn["score"] <= 7
    assert b_warn["level"] == "warning"
    assert b_warn["verdict"] == "есть риски"
    assert b_warn["breakdown"]["price_penalty"] >= 2
    assert b_warn["premium_comparison"]["verdict"] == "overpaid"
    assert any(d["source"] == "price" for d in b_warn["deductions"])

    # 3) Эконом-полис «Меридиан» с завышенной премией 100 000 ₽ → 1..4 («не советуем», bad)
    # (родная премия 48 500 заменяется; CatBoost-вилка для Camry 2022/Москва ≈ 71 204 → 100k = переплата 1.40)
    overpaid_cheap = CHEAP.replace("48 500", "100 000")
    r_bad = client.post("/api/v1/policy/score", json={"text": overpaid_cheap})
    assert r_bad.status_code == 200
    b_bad = r_bad.json()
    assert 1 <= b_bad["score"] <= 4
    assert b_bad["level"] == "bad"
    assert b_bad["verdict"] == "не советуем"
    assert b_bad["breakdown"]["coverage_penalty"] >= 4
    assert b_bad["breakdown"]["exclusions_penalty"] >= 2
    assert b_bad["breakdown"]["price_penalty"] >= 2


def test_score_validation_and_llm_fallback(monkeypatch):
    from app.services import gigachat as gigachat_module

    assert client.post("/api/v1/policy/score", json={"text": "коротко"}).status_code == 422

    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: (_ for _ in ()).throw(gigachat_module.GigaChatError("503")),
    )
    r = client.post("/api/v1/policy/score", json={"text": FULL})
    assert r.status_code == 200
    body = r.json()
    assert body["score"] == 8
    assert body["extraction_mode"] == "rules"
    assert "фолбэк" in body["note"]


# ---------- LangGraph RAG-аудит (retrieve → extract → verify → verdict) ----------


def test_audit_endpoint_includes_verified_rag_findings_and_feeds_pdf_report():
    import io
    from pypdf import PdfReader

    r = client.post("/api/v1/policy/audit", json={"text": CHEAP})
    assert r.status_code == 200
    body = r.json()

    # Базовые дыры не сломаны
    assert {m["category"] for m in body["missing_coverage"]} == {"nature", "glass", "tow", "assistance"}
    # RAG-контур вернул верифицированные находки из data/rules_raw/
    assert body["audit_mode"] == "langgraph_rules"
    assert body["verified_count"] >= 3
    assert len(body["rag_findings"]) == body["verified_count"]
    assert body["rejected_hallucinations"] == 0

    for finding in body["rag_findings"]:
        assert finding["quote_verified"] is True
        assert finding["quote"]
        assert finding["source"]
        assert finding["section"]
        assert finding["url"].startswith("https://")
        assert "пересказ" in finding["verdict"].lower()

    # В «Меридиан» выплата 25 рабочих дней против 20 рабочих дней в корпусе РГС № 171 → conflict
    payout_findings = [f for f in body["rag_findings"] if "выплат" in f["topic"].lower()]
    assert payout_findings and payout_findings[0]["status"] == "conflict"

    # Проверяем, что те же RAG-данные попадают в PDF-отчёт Тимофея (/api/v1/policy/report)
    pdf_resp = client.post("/api/v1/policy/report", json={"text": CHEAP})
    assert pdf_resp.status_code == 200
    pdf_text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf_resp.content)).pages)
    assert "СВЕРКА С НОРМАТИВНЫМ КОРПУСОМ" in pdf_text


def test_langgraph_verify_rejects_hallucinated_citations():
    from app.services.rag_audit import run_rag_audit
    from app.services.rag_store import RULES_RAW_DIR, load_raw_rule_chunks

    # Берём реальное предложение из корпуса КАСКО и два выдуманных утверждения
    casco_chunks = [c for c in load_raw_rule_chunks(RULES_RAW_DIR) if c["product"] == "КАСКО"]
    real_chunk = casco_chunks[0]
    real_sentence = real_chunk["текст"].split(".")[0] + "."

    class HallucinatingLLM:
        enabled = True

        def chat(self, system, user, temperature=0.1):
            return json.dumps(
                {
                    "findings": [
                        {
                            "chunk_id": real_chunk["id"],
                            "topic": "Реальная норма из корпуса",
                            "status": "aligned",
                            "quote": real_sentence,
                            "verdict": "Это утверждение опирается на реальный чанк",
                        },
                        {
                            "chunk_id": "fake_gk_999::1",
                            "topic": "Выдуманная статья закона",
                            "status": "conflict",
                            "quote": "По статье 9999 ГК РФ страховщик обязан платить за падение метеорита.",
                            "verdict": "Галлюцинация №1 с несуществующим источником",
                        },
                        {
                            "chunk_id": real_chunk["id"],
                            "topic": "Подмена текста в реальном чанке",
                            "status": "conflict",
                            "quote": "Страховщик обязан выплатить компенсацию в течение 2 часов наличными.",
                            "verdict": "Галлюцинация №2 с выдуманной цитатой под реальным id",
                        },
                    ]
                },
                ensure_ascii=False,
            )

    res = run_rag_audit(policy_text=FULL, product="casco", llm_client=HallucinatingLLM())
    assert res["audit_mode"] == "langgraph_llm"
    assert res["verified_count"] == 1
    assert res["rejected_hallucinations"] == 2
    assert res["rag_findings"][0]["topic"] == "Реальная норма из корпуса"
    assert res["rag_findings"][0]["source"] == real_chunk["источник"]


def test_langgraph_verify_recovers_when_all_llm_citations_are_hallucinated():
    from app.services.rag_audit import run_rag_audit

    class PureHallucinationLLM:
        enabled = True

        def chat(self, system, user, temperature=0.1):
            return json.dumps(
                {
                    "findings": [
                        {
                            "chunk_id": "nonexistent::99",
                            "topic": "Фейк",
                            "status": "conflict",
                            "quote": "Полностью выдуманная цитата, которой нет ни в одном документе.",
                            "verdict": "Галлюцинация",
                        }
                    ]
                },
                ensure_ascii=False,
            )

    res = run_rag_audit(policy_text=CHEAP, product="casco", llm_client=PureHallucinationLLM())
    assert res["rejected_hallucinations"] == 1
    assert res["verified_count"] >= 2
    assert res["audit_mode"] == "langgraph_rules"
    assert "отклонены шагом verify" in res["note"]


def test_audit_falls_back_cleanly_when_rag_store_unavailable():
    from app.services.auditor import audit_policy

    class BrokenStore:
        def query(self, *args, **kwargs):
            raise RuntimeError("ChromaDB unavailable")

    res = audit_policy(CHEAP, product="casco", rag_store=BrokenStore())
    assert {m["category"] for m in res["missing_coverage"]} == {"nature", "glass", "tow", "assistance"}
    assert res["audit_mode"] == "base_rules_fallback"
    assert res["rag_findings"] == []
    assert "фолбэк" in res["note"].lower()


# ---------- Кастомный вопрос в /api/v1/policy/simulate ----------


@pytest.mark.parametrize(
    "question,policy_text,expected_verdict",
    [
        ("а если я сам поцарапал?", CHEAP, "paid"),
        ("а если я сам поцарапал?", SAMPLE, "paid"),
        ("град побил машину", CHEAP, "denied"),
        ("град побил машину", FULL, "hole"),
        ("друг на моей машине поучаствовал в гонке и разбил её", CHEAP, "denied"),
        ("машину угнали со стоянки", FULL, "paid"),
        ("машину угнали со стоянки", CHEAP, "paid"),
        ("машину угнали со стоянки", SAMPLE, "paid"),
        ("соседский ребёнок разбил фару мячом", CHEAP, "denied"),
        ("фара лопнула от перепада температур", FULL, "paid"),
        ("сломалось сцепление", CHEAP, "denied"),
        ("у меня осаго, я врезался в bmw", CHEAP, "hole"),
    ],
)
def test_simulate_custom_question_golden_set(question, policy_text, expected_verdict):
    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()

    r = client.post("/api/v1/policy/simulate", json={"text": policy_text, "question": question})
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    ans = items[0]
    assert ans["event_key"] == "custom_question"
    assert ans["verdict"] == expected_verdict
    if ans["quote"]:
        assert ans["quote_verified"] is True


def test_simulate_custom_question_llm_quote_verification_and_fallback(monkeypatch):
    from app.services import gigachat as gigachat_module

    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        limiter.reset()

    # 1) LLM возвращает дословную цитату из FULL → quote_verified=True
    real_quote = "Покрывает повреждения стеклянных элементов, фар, люков и зеркал, даже если они получены без ДТП."
    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: json.dumps(
            {
                "event": "Треснуло лобовое стекло",
                "verdict": "paid",
                "reason": "Стёкла покрываются даже без ДТП.",
                "quote": real_quote,
                "confidence": 1.0,
            },
            ensure_ascii=False,
        ),
    )
    r_ok = client.post(
        "/api/v1/policy/simulate",
        json={"text": FULL, "question": "треснуло лобовое стекло от камня"},
    )
    assert r_ok.status_code == 200
    ans_ok = r_ok.json()[0]
    assert ans_ok["extraction_mode"] == "llm"
    assert ans_ok["verdict"] == "paid"
    assert ans_ok["quote_verified"] is True
    assert ans_ok["quote"] == real_quote

    # 2) LLM выдумывает цитату, которой нет в полисе → quote скрывается, quote_verified=False
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: json.dumps(
            {
                "event": "Повреждение шин",
                "verdict": "paid",
                "reason": "Якобы покрыто.",
                "quote": "Пункт 99.9: Страховщик бесплатно меняет все четыре шины каждый сезон.",
                "confidence": 0.95,
            },
            ensure_ascii=False,
        ),
    )
    r_halluc = client.post(
        "/api/v1/policy/simulate",
        json={"text": FULL, "question": "проколол колесо во дворе"},
    )
    assert r_halluc.status_code == 200
    ans_halluc = r_halluc.json()[0]
    assert ans_halluc["quote"] == ""
    assert ans_halluc["quote_verified"] is False
    assert ans_halluc["confidence"] <= 0.5
    assert "verify" in ans_halluc["note"]

    # 3) Короткий/пустой вопрос → 422
    assert client.post("/api/v1/policy/simulate", json={"text": FULL, "question": "  "}).status_code == 422


def test_cheap_policy_extracts_all_12_exclusions_including_other_and_uninsured_equipment():
    r = client.post("/api/v1/policy/analyze", json={"text": CHEAP})
    assert r.status_code == 200
    exclusions = r.json()["exclusions"]
    assert len(exclusions) == 12

    other_excs = [e for e in exclusions if e["category"] == "other"]
    assert len(other_excs) == 5
    originals_joined = "\n".join(e["original"] for e in other_excs)
    for snippet in (
        "не застраховано",
        "моральный вред",
        "естественный износ",
        "такси или в каршеринге",
        "передаче управления",
    ):
        assert snippet in originals_joined
    assert all("Прочие ограничения" in e["human"] for e in other_excs)


def test_simulate_rejects_event_key_and_question_together():
    """Конфликт входов: типовое событие и свой вопрос одновременно → 422, а не тихой победой вопроса."""
    body = {"text": CHEAP, "event_key": "crash_at_fault", "question": "машину угнали со стоянки"}
    assert client.post("/api/v1/policy/simulate", json=body).status_code == 422


def test_score_osago_policy_uses_osago_etalon():
    """ОСАГО-полис оценивается против эталона ОСАГО, а не КАСКО (issue из ревью 51899c1)."""
    text = (
        "Полис ОСАГО серии ААА № 12345678. Страховщик аккредитован. "
        "Период страхования 12 месяцев. Территория преимущественного использования — Екатеринбург."
    )
    r = client.post("/api/v1/policy/score", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    coverage_cats = [d["category"] for d in body["deductions"] if d["source"] == "coverage"]
    assert coverage_cats == ["third_party_liability", "europe_protocol"]


def test_score_dms_policy_with_etalon_counts_holes():
    """Эталон ДМС настроен (base_rules["dms"]) — скоринг вычитает дыры покрытия."""
    text = (
        "Программа добровольного медицинского страхования (ДМС). "
        "Страховая сумма по программе: 500 000 рублей. Период страхования 12 месяцев."
    )
    r = client.post("/api/v1/policy/score", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    note = body["breakdown"]["coverage_note"]
    assert "Не хватает 8 из 8" in note
    coverage_deductions = [d for d in body["deductions"] if d["source"] == "coverage"]
    assert len(coverage_deductions) == 8









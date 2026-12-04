"""Тесты загрузки, парсинга и краевых сценариев анализа полисов."""
import io
import time

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.api import routes_policy
from app.main import app

client = TestClient(app)


def make_pdf_bytes(text: str) -> bytes:
    """Собирает минимальный валидный одностраничный PDF с текстовым слоем без внешних утилит."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})})
    page[NameObject("/Resources")] = resources

    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    lines = escaped.splitlines() or [escaped]
    ops = ["BT", "/F1 12 Tf", "50 780 Td"]
    for idx, line in enumerate(lines):
        if idx > 0:
            ops.append("0 -16 Td")
        ops.append(f"({line}) Tj")
    ops.append("ET")

    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("latin-1", errors="replace"))
    page[NameObject("/Contents")] = writer._add_object(stream)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_blank_pdf_bytes() -> bytes:
    """PDF без текстового слоя (имитация скана)."""
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_valid_pdf_upload():
    pdf_bytes = make_pdf_bytes(
        "Insurance policy CASCO SG-2026. Coverage includes crash damage and theft."
    )
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["chars"] >= 50
    assert body["sentences"] >= 2
    assert "Insurance policy CASCO" in body["text_preview"]
    assert body["text"] == "Insurance policy CASCO SG-2026. Coverage includes crash damage and theft."


def test_parse_valid_txt_upload():
    raw_txt = (
        "Страховая компания покрывает повреждения автомобиля при ДТП. "
        "Угон признаётся страховым случаем."
    )
    txt_bytes = raw_txt.encode("utf-8")
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("policy.txt", txt_bytes, "text/plain")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["chars"] > 40
    assert body["sentences"] == 2
    assert body["text"] == raw_txt


def test_parse_scan_pdf_without_text_layer_returns_ocr_hint():
    scan_bytes = make_blank_pdf_bytes()
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("scan.pdf", scan_bytes, "application/pdf")},
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "не содержит текстового слоя" in detail
    assert "OCR" in detail


def test_parse_corrupted_pdf_returns_422_not_500():
    for payload in (b"not a pdf at all", b"%PDF-1.4\nbroken xref stream"):
        r = client.post(
            "/api/v1/policy/parse",
            files={"file": ("broken.pdf", payload, "application/pdf")},
        )
        assert r.status_code == 422
        assert "повреждён" in r.json()["detail"] or "формат" in r.json()["detail"]


def test_parse_unsupported_file_type_returns_422():
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("archive.png", b"\x89PNG\r\n\x1a\n...", "image/png")},
    )
    assert r.status_code == 422


def test_parse_oversized_file_returns_413(monkeypatch):
    monkeypatch.setattr(routes_policy, "MAX_FILE_BYTES", 64)
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("big.txt", b"A" * 100, "text/plain")},
    )
    assert r.status_code == 413


def test_wrapped_pdf_text_matches_clean_txt_extraction():
    from app.services import extractor

    clean_txt = (
        "1. ПРЕДМЕТ СТРАХОВАНИЯ\n"
        "Страховая компания покрывает повреждения транспортного средства при ДТП.\n\n"
        "2. ИСКЛЮЧЕНИЯ ИЗ ПОКРЫТИЯ\n"
        "4.1. Не является страховым случаем повреждение, полученное, если за рулём находился водитель в состоянии алкогольного опьянения.\n"
        "- Не покрывает страховая компания повреждения стеклянных элементов, фар и зеркал, полученные без ДТП."
    )
    broken_pdf_like = (
        "1. ПРЕДМЕТ СТРАХОВАНИЯ\n"
        "Страховая компания покры-\u00ad\n"
        "вает повреждения\u00a0транспортного   средства\n"
        "при ДТП.\n\n"
        "2. ИСКЛЮЧЕНИЯ ИЗ ПОКРЫТИЯ\n"
        "4.1. Не является страховым случаем повреждение,\n"
        "полученное, если за рулём находи-\n"
        "лся водитель в состоянии алкогольного\n"
        "опьянения.\n"
        "- Не покрывает страховая компания повреждения стеклянных\n"
        "элементов, фар и зеркал, полученные без ДТП."
    )

    assert extractor.extract_coverage(broken_pdf_like) == extractor.extract_coverage(clean_txt)
    broken_excl = [(e["category"], e["original"]) for e in extractor.extract_exclusions(broken_pdf_like)]
    clean_excl = [(e["category"], e["original"]) for e in extractor.extract_exclusions(clean_txt)]
    assert broken_excl == clean_excl


def test_parse_pdf_normalizes_hyphen_wraps():
    pdf_bytes = make_pdf_bytes(
        "Insurance policy CASCO SG-2026.\nCoverage includes crash dam-\nage and vehicle theft."
    )
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("wrapped.pdf", pdf_bytes, "application/pdf")},
    )
    assert r.status_code == 200
    assert "crash damage and vehicle theft." in r.json()["text_preview"]


def test_parse_cp1251_txt_upload():
    cp1251_bytes = (
        "Страховая компания покрывает повреждения автомобиля при ДТП и угон."
    ).encode("cp1251")
    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("win1251.txt", cp1251_bytes, "text/plain")},
    )
    assert r.status_code == 200
    assert "Страховая компания покрывает" in r.json()["text_preview"]


def test_parse_encrypted_pdf_returns_422():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.encrypt("user-secret", algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)

    r = client.post(
        "/api/v1/policy/parse",
        files={"file": ("locked.pdf", buf.getvalue(), "application/pdf")},
    )
    assert r.status_code == 422
    assert "паролем" in r.json()["detail"]


def test_parse_form_text_and_boundary_errors():
    r_missing = client.post("/api/v1/policy/parse")
    assert r_missing.status_code == 422

    r_empty_file = client.post(
        "/api/v1/policy/parse",
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert r_empty_file.status_code == 422

    r_short = client.post("/api/v1/policy/parse", data={"text": "коротко"})
    assert r_short.status_code == 422

    r_over_ascii = client.post("/api/v1/policy/parse", data={"text": "B" * 200_001})
    assert r_over_ascii.status_code == 413

    r_over_file = client.post(
        "/api/v1/policy/parse",
        files={"file": ("over200k.txt", ("Б" * 200_001).encode("utf-8"), "text/plain")},
    )
    assert r_over_file.status_code == 413

    # URL-encoded кириллица > 1 МБ отсекается лимитом Starlette Form (400) до роута, без 500
    r_over_urlencoded = client.post("/api/v1/policy/parse", data={"text": "Б" * 200_001})
    assert r_over_urlencoded.status_code in (400, 413)

    r_ok = client.post(
        "/api/v1/policy/parse",
        data={"text": "Страховая компания покрывает повреждения автомобиля при ДТП."},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["sentences"] == 1


@pytest.mark.parametrize(
    "event_key",
    ["crash_at_fault", "theft", "nature", "drunk_crash", "glass_no_crash"],
)
def test_simulate_single_event_filter(event_key):
    text = (
        "Страховая компания покрывает повреждения автомобиля при ДТП. "
        "Не является страховым случаем управление в состоянии опьянения."
    )
    r = client.post(
        "/api/v1/policy/simulate",
        json={"text": text, "event_key": event_key},
    )
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    assert items[0]["event_key"] == event_key


def test_analyze_falls_back_when_llm_returns_non_json(monkeypatch):
    from app.services import gigachat as gigachat_module

    monkeypatch.setattr(gigachat_module.gigachat, "enabled", True)
    monkeypatch.setattr(
        gigachat_module.gigachat,
        "chat",
        lambda *a, **kw: "Извините, не могу разобрать документ в формате JSON.",
    )
    text = (
        "Страховая компания покрывает повреждения при ДТП. "
        "Не покрывает повреждения стекол и фар без ДТП."
    )
    r = client.post("/api/v1/policy/analyze", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    assert body["extraction_mode"] == "rules"
    assert "ValueError" in body["note"]
    assert {e["category"] for e in body["exclusions"]} == {"glass"}


def test_rule_based_analyze_meets_2s_sla_up_to_200k():
    chunk = (
        "Страховая компания покрывает повреждения транспортного средства при ДТП. "
        "Не является страховым случаем управление в состоянии алкогольного опьянения.\n"
    )
    large_policy = (chunk * 1200)[:195_000]
    started = time.perf_counter()
    r = client.post("/api/v1/policy/analyze", json={"text": large_policy})
    elapsed = time.perf_counter() - started
    assert r.status_code == 200
    assert elapsed < 2.0



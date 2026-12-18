"""Роуты разбора полиса: parse → analyze → simulate / audit."""
import io
from pathlib import Path
from typing import Dict, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app import dms
from app.schemas import (
    DMS_EVENTS,
    AuditResult,
    PolicyAnalysis,
    PolicyCompareRequest,
    PolicyCompareResult,
    PolicyScoreResult,
    PolicyTextRequest,
    SimulationResult,
    SimulateRequest,
)
from app.security import POLICY_RATE_LIMIT, policy_limiter
from app.services import auditor, calculator, comparator, extractor, scorer, simulator
from app.services.gigachat import GigaChatError
from app.services.llm import extraction_mode
from app.services.llm_extract import extract_with_llm

router = APIRouter(prefix="/api/v1/policy", tags=["policy"])

MAX_TEXT_LEN = 200_000
MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 МБ: защита памяти до парсинга PDF
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "text/plain",
    "application/octet-stream",
    "",
}

SAMPLE_POLICIES = {
    "pulse": Path(__file__).resolve().parents[3] / "data" / "sample_dms_pulse.txt",
    "ritm": Path(__file__).resolve().parents[3] / "data" / "sample_dms_ritm.txt",
    "strakhgarant": Path(__file__).resolve().parents[3] / "data" / "sample_policy_full.txt",
    "meridian": Path(__file__).resolve().parents[3] / "data" / "sample_policy_cheap.txt",
}


@router.get("/sample")
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def sample_policy(request: Request, policy: str = "strakhgarant"):
    """Учебные полисы КАСКО и ДМС."""
    path = SAMPLE_POLICIES.get(policy)
    if path is None:
        raise HTTPException(
            status_code=404,
            detail=f"Полис «{policy}» не найден. Доступны: {', '.join(SAMPLE_POLICIES)}.",
        )
    return {"text": path.read_text(encoding="utf-8")}


async def _read_uploaded_text(file: UploadFile) -> str:
    # @security-review: Саня — валидация размера файла в памяти, MIME/magic-bytes PDF и обработка без записи на диск (НФТ-5)
    raw = await file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Файл слишком большой (максимум 10 МБ)",
        )
    if not raw:
        raise HTTPException(
            status_code=422,
            detail="Загруженный файл пуст",
        )

    filename = (file.filename or "").lower()
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Неподдерживаемый тип файла: загрузите PDF (.pdf) или текстовый файл (.txt)",
        )

    is_pdf = raw.startswith(b"%PDF-")
    if not is_pdf and (filename.endswith(".pdf") or content_type == "application/pdf"):
        raise HTTPException(
            status_code=422,
            detail="Не удалось прочитать PDF-файл: документ повреждён или имеет неверный формат",
        )
    is_txt = filename.endswith(".txt") or content_type == "text/plain"
    if not is_pdf and not is_txt:
        raise HTTPException(
            status_code=422,
            detail="Поддерживаются только файлы PDF (.pdf) и текст (.txt)",
        )

    if is_pdf:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError, PdfStreamError

        try:
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted and reader.decrypt("") == 0:
                raise HTTPException(
                    status_code=422,
                    detail="PDF защищён паролем — загрузите открытый документ или вставьте текст вручную",
                )
            pages = [(page.extract_text() or "") for page in reader.pages]
        except HTTPException:
            raise
        except (PdfReadError, PdfStreamError, ValueError, KeyError, IndexError, OSError) as exc:
            raise HTTPException(
                status_code=422,
                detail="Не удалось прочитать PDF-файл: документ повреждён или имеет неверный формат",
            ) from exc

        extracted = extractor.normalize_policy_text("\n".join(pages))
        if len(extracted) < 20:
            raise HTTPException(
                status_code=422,
                detail=(
                    "PDF не содержит текстового слоя (вероятно, это скан). "
                    "Распознавание сканов (OCR) вне скоупа демо — вставьте текст полиса вручную."
                ),
            )
        return extracted

    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="ignore")


@router.post("/parse")
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def parse_policy(
    request: Request,
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
):
    """Шаг 1: полис PDF/текст → чистый текст (pypdf) + количество предложений."""
    if file is None and not text:
        raise HTTPException(status_code=422, detail="Нужен файл (PDF/TXT) или поле text")
    content = await _read_uploaded_text(file) if file is not None else text
    content = (content or "").strip()
    if len(content) < 20:
        raise HTTPException(status_code=422, detail="Текст полиса слишком короткий или не распознан")
    if len(content) > MAX_TEXT_LEN:
        raise HTTPException(status_code=413, detail="Полис слишком большой для демо (лимит 200 000 символов)")
    sentences = extractor.split_sentences(content)
    return {
        "chars": len(content),
        "sentences": len(sentences),
        "text": content,
        "text_preview": content[:400],
    }


def _extract_policy_terms(text: str) -> Tuple[Dict, str, str]:
    """Единая точка извлечения покрытий и исключений (LLM с детерминированным фолбэком)."""
    if _detect_product(text) == "dms":
        return dms.analyze(text), "rules", ""
    note = ""
    analysis: Optional[Dict] = None
    mode = extraction_mode()
    if mode == "llm":
        try:
            # @security-review: Саня — в LLM-режиме срез текста полиса отправляется в GigaChat API
            analysis = extract_with_llm(text)
        except (GigaChatError, ValueError, KeyError, TypeError) as exc:
            note = f"GigaChat недоступен ({type(exc).__name__}) — использован rule-based фолбэк"
    if analysis is None:
        mode = "rules"
        analysis = {
            "coverage": extractor.extract_coverage(text),
            "exclusions": extractor.extract_exclusions(text),
        }
    return analysis, mode, note


def _detect_product(text: str) -> str:
    """Продукт по упоминанию в тексте: от него зависит эталон базы правил."""
    if dms.matches(text):
        return "dms"
    upper = text[:2000].upper()
    if "ОСАГО" in upper:
        return "osago"
    return "casco"


@router.post("/analyze", response_model=PolicyAnalysis)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def analyze_policy(request: Request, payload: PolicyTextRequest):
    """Шаг 2+3: извлечение условий и исключений + «перевод на человеческий».

    Основной путь — GigaChat (LLM, точность целим в ≥ 0.85 по разметке).
    Без ключа или при ошибке API — детерминированный rule-based фолбэк.
    """
    analysis, mode, note = _extract_policy_terms(payload.text)
    return PolicyAnalysis(**analysis, extraction_mode=mode, note=note)


@router.post("/simulate", response_model=list[SimulationResult])
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def simulate_policy(request: Request, payload: SimulateRequest):
    """Шаг 4: симуляция «что если» по 5 событиям или свободному вопросу клиента."""
    if payload.event_key and payload.question:
        raise HTTPException(
            status_code=422,
            detail="Выберите одно: типовое событие (event_key) или свой вопрос (question)",
        )
    # TODO(@sync: Глеб — уточнить, передавать ли с фронта готовые coverage/exclusions из /analyze, чтобы избежать повторного вызова LLM до кэша P1-4)
    analysis, _, _ = _extract_policy_terms(payload.text)
    medical = "services" in analysis
    if payload.event_key and (payload.event_key in DMS_EVENTS) != medical:
        raise HTTPException(422, "Ситуация не подходит для этого вида страхования.")
    if medical:
        return dms.simulate(analysis["services"], payload.question, payload.event_key)
    return simulator.simulate(
        payload.text,
        payload.event_key,
        coverage=analysis["coverage"],
        exclusions=analysis["exclusions"],
        question=payload.question,
    )


@router.post("/audit", response_model=AuditResult)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def audit_policy(request: Request, payload: PolicyTextRequest):
    """Агент-аудитор «дыр»: эталон base_rules.json + LangGraph RAG-сверка с корпусом правил."""
    analysis, _, extract_note = _extract_policy_terms(payload.text)
    result = auditor.audit_policy(
        payload.text,
        product=_detect_product(payload.text),
        use_rag="services" not in analysis,
        coverage=analysis["coverage"],
        exclusions=analysis["exclusions"],
    )
    if extract_note:
        result["note"] = f"{extract_note}; {result.get('note', '')}".strip("; ")
    return AuditResult(**result, services=analysis.get("services"))


@router.post("/score", response_model=PolicyScoreResult)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def score_policy_endpoint(request: Request, payload: PolicyTextRequest):
    """Оценка полиса 1–10 детерминированной формулой (покрытие / исключения / цена)."""
    analysis, mode, note = _extract_policy_terms(payload.text)
    if "services" in analysis:
        return PolicyScoreResult(**dms.score(analysis["services"]))
    premium_info = calculator.compare_premium(payload.text)
    scored = scorer.score_policy(
        text=payload.text,
        coverage=analysis["coverage"],
        exclusions=analysis["exclusions"],
        premium_comparison=premium_info,
        product=_detect_product(payload.text),
    )
    return PolicyScoreResult(
        **scored,
        product=_detect_product(payload.text),
        extraction_mode=mode,
        note=note,
    )


@router.post("/compare", response_model=PolicyCompareResult)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def compare_policies(request: Request, payload: PolicyCompareRequest):
    """Сравнение двух полисов по категориям покрытий и исключений."""
    product = _detect_product(payload.text_a)
    if product != _detect_product(payload.text_b):
        raise HTTPException(422, "Выберите полисы одного вида, например две программы ДМС.")
    if product == "dms":
        left, right = (dms.analyze(text)["services"] for text in (payload.text_a, payload.text_b))
        for label, services in (("A", left), ("B", right)):
            if not any(s["quotes"] for s in services):
                raise HTTPException(422, f"Полис {label}. {dms.NO_TERMS}")
        return PolicyCompareResult(**dms.compare(left, right, payload.label_a, payload.label_b))
    analysis_a, mode_a, note_a = _extract_policy_terms(payload.text_a)
    analysis_b, mode_b, note_b = _extract_policy_terms(payload.text_b)

    combined_mode = "llm" if (mode_a == "llm" and mode_b == "llm") else "rules"
    notes = []
    for n in (note_a, note_b):
        if n and n not in notes:
            notes.append(n)

    comparison = comparator.compare_policies(
        product=product,
        analysis_a=analysis_a,
        analysis_b=analysis_b,
        label_a=payload.label_a,
        label_b=payload.label_b,
    )
    return PolicyCompareResult(
        **comparison,
        extraction_mode=combined_mode,
        note="; ".join(notes),
    )

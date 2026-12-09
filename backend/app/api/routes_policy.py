"""Роуты разбора полиса: parse → analyze → simulate / audit."""
import io
from pathlib import Path
from typing import Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.schemas import AuditResult, PolicyAnalysis, PolicyTextRequest, SimulationResult, SimulateRequest
from app.services import auditor, extractor, simulator
from app.services.gigachat import GigaChatError
from app.services.llm import extraction_mode
from app.services.llm_extract import extract_with_llm

router = APIRouter(prefix="/api/v1/policy", tags=["policy"])

MAX_TEXT_LEN = 200_000

SAMPLE_POLICIES = {
    "strakhgarant": Path(__file__).resolve().parents[3] / "data" / "sample_policy_full.txt",
    "meridian": Path(__file__).resolve().parents[3] / "data" / "sample_policy_cheap.txt",
}


@router.get("/sample")
async def sample_policy(policy: str = "strakhgarant"):
    """Примеры полисов КАСКО: strakhgarant — полный, meridian — «эконом»."""
    path = SAMPLE_POLICIES.get(policy)
    if path is None:
        raise HTTPException(
            status_code=404,
            detail=f"Полис «{policy}» не найден. Доступны: {', '.join(SAMPLE_POLICIES)}.",
        )
    return {"text": path.read_text(encoding="utf-8")}


def _read_uploaded_text(file: UploadFile) -> str:
    raw = file.file.read()
    suffix = (file.filename or "").lower()
    if suffix.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n".join(pages)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="ignore")


@router.post("/parse")
async def parse_policy(
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
):
    """Шаг 1: полис PDF/текст → чистый текст (pypdf) + количество предложений."""
    if file is None and not text:
        raise HTTPException(status_code=422, detail="Нужен файл (PDF/TXT) или поле text")
    content = _read_uploaded_text(file) if file else text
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


@router.post("/analyze", response_model=PolicyAnalysis)
async def analyze_policy(payload: PolicyTextRequest):
    """Шаг 2+3: извлечение условий и исключений + «перевод на человеческий».

    Основной путь — GigaChat (LLM, точность целим в ≥ 0.85 по разметке).
    Без ключа или при ошибке API — детерминированный rule-based фолбэк.
    """
    note = ""
    analysis: Optional[Dict] = None
    mode = extraction_mode()
    if mode == "llm":
        try:
            analysis = extract_with_llm(payload.text)
        except (GigaChatError, ValueError, KeyError, TypeError) as exc:
            note = f"GigaChat недоступен ({type(exc).__name__}) — использован rule-based фолбэк"
    if analysis is None:
        mode = "rules"
        analysis = {
            "coverage": extractor.extract_coverage(payload.text),
            "exclusions": extractor.extract_exclusions(payload.text),
        }
    return PolicyAnalysis(**analysis, extraction_mode=mode, note=note)


@router.post("/simulate", response_model=list[SimulationResult])
async def simulate_policy(payload: SimulateRequest):
    """Шаг 4: симуляция «что если» по 5 событиям."""
    return simulator.simulate(payload.text, payload.event_key)


@router.post("/audit", response_model=AuditResult)
async def audit_policy(payload: PolicyTextRequest):
    """Агент-аудитор «дыр»: полис против базы публичных правил."""
    result = auditor.audit_policy(payload.text, product="casco")
    return AuditResult(**result)

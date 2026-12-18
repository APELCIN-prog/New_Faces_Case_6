"""PDF-эндпоинты (Тимофей): отчёт аудитора и генератор демо-полиса.

Переиспользует единый пайплайн извлечения из routes_policy (тот же
extract-фолбэк, что в /analyze — без дублирования логики LLM/rules).
"""
import io

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app import dms
from app.api.routes_policy import _detect_product, _extract_policy_terms
from app.schemas import GeneratePolicyRequest, PolicyTextRequest
from app.security import POLICY_RATE_LIMIT, policy_limiter
from app.services import auditor, calculator, policy_pdf, report_pdf, simulator

router = APIRouter(prefix="/api/v1/policy", tags=["pdf"])

import re as _re


def _requisites(text: str) -> dict:
    """Реквизиты полиса для шапки отчёта: страховщик, страхователь, номер, период."""
    req = {}

    m = _re.search(r"Страховщик:\s*([^\n]{3,90})", text)
    val = _re.split(r",\s*лицензия", m.group(1))[0].strip(" ,.")[:70] if m else None
    if not val or "___" in val:  # подписи с прочерками — не реквизиты
        m = _re.search(r"Страховая компания «([^»]+)»", text)
        val = f"СК «{m.group(1)}»" if m else None
    if val:
        req["Страховщик"] = val

    m = _re.search(r"Страхователь:\s*([^\n,;]{3,60})", text)
    val = m.group(1).strip(" .") if m else None
    if not val or "___" in val:
        m = _re.search(
            r"([А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ][а-яё]+){2}),\s*именуем\w+\s+в\s+дальнейшем\s+«Страхователь»",
            text,
        )
        val = m.group(1) if m else None
    if val:
        req["Страхователь"] = val

    m = _re.search(r"[Сс]ери[яю]\s+([А-ЯЁA-Z]{2,6})\s*№\s*([0-9A-Z\-]{4,20})", text)
    if m:
        req["Полис"] = f"{m.group(1)} № {m.group(2)}"
    else:
        # полисы без серии: «Программа X · Полис № N»
        m = _re.search(r"[Пп]олис\s*№\s*([0-9A-Z\-]{4,20})", text)
        if m:
            req["Полис"] = f"№ {m.group(1)}"

    m = _re.search(r"[Пп]ериод страхования:?\s*([^\n]{5,80})", text)
    if m:
        req["Период"] = m.group(1).strip()

    return req


@router.post("/report")
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def policy_report(request: Request, payload: PolicyTextRequest):
    """Полный разбор одним PDF: перевод, симуляция, дыры, справедливая цена."""
    analysis, mode, note = _extract_policy_terms(payload.text)
    medical = "services" in analysis
    simulation = dms.simulate(analysis["services"]) if medical else simulator.simulate(
        payload.text, coverage=analysis["coverage"], exclusions=analysis["exclusions"],
    )
    audit = auditor.audit_policy(payload.text, product=_detect_product(payload.text),
                                 coverage=analysis["coverage"], exclusions=analysis["exclusions"],
                                 use_rag=not medical)
    premium = {} if medical else calculator.compare_premium(payload.text)

    try:
        pdf = report_pdf.build_report_pdf(
            chars=len(payload.text),
            extraction_mode=mode,
            pipeline_note=note,
            requisites=_requisites(payload.text),
            coverage=analysis["coverage"],
            exclusions=analysis["exclusions"],
            simulation=simulation,
            audit=audit,
            premium_comparison=premium,
            services=analysis.get("services"),
        )
    except RuntimeError as exc:  # шрифты не найдены — проблема окружения, а не ввода
        raise HTTPException(status_code=500, detail=str(exc))

    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="insurance-audit-report.pdf"'},
    )


# Совместимость с прежними API-клиентами. В интерфейсе генератора нет.
@router.post("/generate", include_in_schema=False)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def generate_policy(request: Request, payload: GeneratePolicyRequest):
    """Демо-цикл «не дай себя надуть»: полис с вашей премией → загрузите в разбор."""
    try:
        pdf = policy_pdf.build_policy_pdf(
            car_value=payload.car_value,
            premium=payload.premium,
            franchise=payload.franchise,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="policy_meridian_demo.pdf"'},
    )

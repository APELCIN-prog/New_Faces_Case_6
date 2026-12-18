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

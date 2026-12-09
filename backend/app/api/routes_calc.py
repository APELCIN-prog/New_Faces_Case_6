"""Калькуляторы: справедливая цена ОСАГО по тарифам ЦБ. Контракт: docs/api-contract.md."""
from fastapi import APIRouter, HTTPException, Request

from app.schemas import OsagoCalcRequest, OsagoCalcResult
from app.security import POLICY_RATE_LIMIT, policy_limiter
from app.services import calculator

router = APIRouter(prefix="/api/v1/calc", tags=["calc"])


@router.post("/osago", response_model=OsagoCalcResult)
@policy_limiter.limit(POLICY_RATE_LIMIT)
async def calc_osago(request: Request, payload: OsagoCalcRequest):
    """Вилка цены ОСАГО (min/typical/max) по формулам Банка России."""
    try:
        return calculator.calc_osago(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

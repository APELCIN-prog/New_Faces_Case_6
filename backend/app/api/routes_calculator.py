"""Калькулятор ОСАГО (демо-тариф)."""
from fastapi import APIRouter, HTTPException

from app.config import settings
from app.schemas import OsagoBreakdown, OsagoRequest, OsagoResponse

router = APIRouter(prefix="/api/v1/calculator", tags=["calculator"])

BASE_TARIFF = 4000  # демо-базовый тариф, ₽
KT_BY_REGION = {"Москва": 2.0, "Санкт-Петербург": 1.8, "Екатеринбург": 1.6, "Другой регион": 1.0}


def _kvos(age: int, experience: int) -> float:
    if age < 22 and experience < 3:
        return 1.93
    if age < 22:
        return 1.7
    if experience < 3:
        return 1.6
    return 1.0


def _km(power: int) -> float:
    if power <= 50:
        return 0.6
    if power <= 70:
        return 0.9
    if power <= 100:
        return 1.1
    if power <= 120:
        return 1.2
    return 1.6


@router.post("/osago", response_model=OsagoResponse)
async def calc_osago(payload: OsagoRequest):
    # Текущие правила: ОСАГО с 18 лет, марка/номер/СТС обязательны.
    if payload.age < settings.MIN_DRIVER_AGE:
        raise HTTPException(
            status_code=400,
            detail="К оформлению ОСАГО принимаются водители от 18 лет.",
        )
    if not payload.make:
        raise HTTPException(status_code=400, detail="Укажите марку автомобиля.")
    if not payload.plate:
        raise HTTPException(status_code=400, detail="Укажите государственный номер.")
    if not payload.sts_number:
        raise HTTPException(status_code=400, detail="Укажите номер СТС.")

    kt = KT_BY_REGION.get(payload.region, 1.0)
    kbm = max(0.46, 1.0 - 0.05 * payload.accident_free_years)
    kvos = _kvos(payload.age, payload.experience_years)
    km = _km(payload.power_hp)
    total = int(round(BASE_TARIFF * kt * kbm * kvos * km))
    return OsagoResponse(
        total=total,
        breakdown=OsagoBreakdown(base_tariff=BASE_TARIFF, kt=kt, kbm=round(kbm, 2), kvos=kvos, km=km, total=total),
        note="Расчёт предварительный. Точную стоимость подтвердит страховщик при оформлении.",
    )

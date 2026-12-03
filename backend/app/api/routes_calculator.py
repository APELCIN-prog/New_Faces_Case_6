"""Калькуляторы ОСАГО (демо-тариф) и каско (заглушка под ML).

Важно: 4 будущие фичи команды здесь НЕ реализованы. Валидация работает
по текущим правилам, но каждая точка ограничения помечена подсказкой
со ссылкой на docs/features-roadmap.md — при внедрении меняем ровно это
место + флаг в app/config.py.
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.config import settings
from app.schemas import OsagoBreakdown, OsagoRequest, OsagoResponse, RoadmapFeature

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


@router.get("/features", response_model=list[RoadmapFeature])
async def roadmap_features():
    """Статус 4 будущих фич — фронт рисует по этому бейджи «в планах»."""
    doc = "docs/features-roadmap.md"
    return [
        RoadmapFeature(id="casco_ml", title="Каско по ML-модели (датасеты + нейросеть)", status="planned", owner="Артём", doc=doc),
        RoadmapFeature(id="unknown_vehicle", title="Расчёт без марки/без номера", status="planned", owner="Глеб + бэкенд", doc=doc),
        RoadmapFeature(id="osago_16", title="ОСАГО с 16 лет", status="planned", owner="Бэкенд + Дима", doc=doc),
        RoadmapFeature(id="no_sts", title="ОСАГО без СТС (ТС не на учёте)", status="planned", owner="Бэкенд", doc=doc),
    ]


@router.post("/osago", response_model=OsagoResponse)
async def calc_osago(payload: OsagoRequest):
    # --- Текущие правила демо (строгие). Каждая ошибка объясняет, что изменится. ---

    # (3) Возраст: сейчас ОСАГО с 18; оформление с 16 — план, флаг MIN_DRIVER_AGE.
    if payload.age < settings.MIN_DRIVER_AGE:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Сейчас ОСАГО оформляется с {settings.MIN_DRIVER_AGE} лет. "
                "Оформление с 16 лет — в дорожной карте: docs/features-roadmap.md (пункт 3)."
            ),
        )

    # (2) Марка и номер: сейчас обязательны; расчёт без них — план, флаги
    # ALLOW_UNKNOWN_MAKE / ALLOW_NO_PLATE.
    if not payload.make:
        raise HTTPException(
            status_code=400,
            detail="Укажите марку авто. Расчёт без марки из каталога — в дорожной карте: docs/features-roadmap.md (пункт 2).",
        )
    if not payload.plate:
        raise HTTPException(
            status_code=400,
            detail="Укажите госномер. Расчёт без номера — в дорожной карте: docs/features-roadmap.md (пункт 2).",
        )

    # (4) СТС: сейчас обязателен; расчёт для ТС не на учёте — план, флаг ALLOW_MISSING_STS.
    if not payload.sts_number:
        raise HTTPException(
            status_code=400,
            detail="Укажите номер СТС. Расчёт для ТС, не стоявшего на учёте, — в дорожной карте: docs/features-roadmap.md (пункт 4).",
        )

    kt = KT_BY_REGION.get(payload.region, 1.0)
    kbm = max(0.46, 1.0 - 0.05 * payload.accident_free_years)
    kvos = _kvos(payload.age, payload.experience_years)
    km = _km(payload.power_hp)
    total = int(round(BASE_TARIFF * kt * kbm * kvos * km))
    return OsagoResponse(
        total=total,
        breakdown=OsagoBreakdown(base_tariff=BASE_TARIFF, kt=kt, kbm=round(kbm, 2), kvos=kvos, km=km, total=total),
        note="Демо-тариф: имитация, не оферта. Реальные коэффициенты и лимиты — отдельная задача.",
    )


@router.post("/casco")
async def calc_casco():
    """(1) Каско по ML-модели — ещё не реализовано.

    Фронт может уже сейчас показывать секцию «Скоро», бэкенд отдаёт
    контракт, под который будет подключаться обученная модель
    (docs/ml-plan.md).
    """
    return JSONResponse(
        status_code=501,
        content={
            "planned": True,
            "message": "Расчёт каско нейросетью пока не реализован — это пункт 1 дорожной карты.",
            "contract": {
                "method": "POST /api/v1/calculator/casco",
                "input": ["make", "model", "year", "power_hp", "region", "driver_age", "driver_experience", "accident_free_years"],
                "output": {"premium_rub": "int", "confidence": "float", "model_version": "str"},
                "docs": ["docs/ml-plan.md", "docs/features-roadmap.md"],
            },
        },
    )

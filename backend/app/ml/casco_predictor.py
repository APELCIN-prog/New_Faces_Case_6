"""Интерфейс ML-модели каско (пункт 1 дорожной карты — ПОКА НЕ РЕАЛИЗОВАН).

План: датасеты + нейросеть, см. docs/ml-plan.md и docs/features-roadmap.md.
Здесь зафиксирован только контракт, чтобы бэкенд и фронт могли
проектироваться заранее под будущее подключение модели.
"""
from typing import Protocol, TypedDict


class CascoFeatures(TypedDict, total=False):
    """Входные признаки будущей модели (черновик контракта из docs/ml-plan.md)."""

    make: str                  # марка; может отсутствовать -> см. пункт 2 дорожной карты
    model: str
    year: int
    power_hp: int
    region: str
    driver_age: int
    driver_experience: int
    accident_free_years: int
    price_rub: int             # рыночная стоимость ТС (опционально)


class CascoPredictor(Protocol):
    def predict(self, features: CascoFeatures) -> int:
        """Возвращает премию каско в рублях."""
        ...


class NotTrainedPredictor:
    """Заглушка до момента, пока Артём не обучит модель.

    Никогда не вызывается в демо: флаг ENABLE_CASCO_ML выключен.
    """

    def predict(self, features: CascoFeatures) -> int:
        raise NotImplementedError(
            "Модель каско ещё не обучена. План: docs/ml-plan.md, "
            "внедрение: docs/features-roadmap.md (пункт 1)."
        )

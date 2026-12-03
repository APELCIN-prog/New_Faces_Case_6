"""Конфигурация и флаги возможностей.

Все 4 будущие фичи из плана команды объявлены здесь флагами,
но ПОКА НЕ РЕАЛИЗОВАНЫ: поведение демо соответствует текущим правилам.
Как включать и что доработать — см. docs/features-roadmap.md.
"""
import os


class Settings:
    app_name = "Insurance Parser Demo API"
    api_version = "v1"
    demo_mode = True  # без GigaChat работает rule-based фолбэк

    # --- GigaChat (инструменты кейса) ---
    gigachat_api_key: str = os.getenv("GIGACHAT_API_KEY", "")

    # --- Дорожная карта: 4 пункта команды (docs/features-roadmap.md) ---
    # 1) Каско по ML-модели (датасеты + нейросеть) — Артём
    ENABLE_CASCO_ML: bool = False
    # 2) Расчёт без марки/без номера — Глеб/Дима (UI) + бэкенд
    ALLOW_UNKNOWN_MAKE: bool = False
    ALLOW_NO_PLATE: bool = False
    # 3) ОСАГО с 16 лет — до внедрения действует правило 18+
    MIN_DRIVER_AGE: int = 18
    # 4) ОСАГО без СТС (ТС не стояло на учёте)
    ALLOW_MISSING_STS: bool = False


settings = Settings()

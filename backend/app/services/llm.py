"""Фасад LLM-слоя. Активный путь — GigaChat (services/gigachat.py),
rule-based остаётся фолбэком без ключа или при ошибке API.
"""
from app.services.gigachat import gigachat


def extraction_mode() -> str:
    return "llm" if gigachat.enabled else "rules"

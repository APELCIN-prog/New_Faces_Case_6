"""Обёртка над GigaChat API. Без ключа — демо-режим (rule-based фолбэк).

Baseline из кейса: Python + LangGraph + GigaChat API. Здесь — точка
расширения: если GIGACHAT_API_KEY задан, перевод и извлечение можно
делегировать модели; иначе возвращаем шаблонный результат.
"""
from app.config import settings


class LLMClient:
    def __init__(self):
        self.enabled = bool(settings.gigachat_api_key)

    @property
    def mode(self) -> str:
        return "llm" if self.enabled else "rules"

    def translate(self, sentence: str, category: str) -> str:
        """TODO(GigaChat): перефраз конкретного пункта полиса простым языком."""
        if not self.enabled:
            raise RuntimeError("GigaChat не настроен — используйте rule-based фолбэк")
        raise NotImplementedError("Подключение GigaChat — задача интеграции (см. docs/architecture.md)")


llm = LLMClient()

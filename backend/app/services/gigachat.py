"""Клиент GigaChat API (baseline кейса: Python + GigaChat API).

Аутентификация: OAuth2 по Authorization key (Basic) → access token,
затем chat/completions. Ключ берётся из GIGACHAT_API_KEY, без него
клиент неактивен и пайплайн работает rule-based.

SSL: серверы GigaChat подписаны российским корневым сертификатом Минцифры.
Для локального демо по умолчанию GIGACHAT_VERIFY_SSL=false; для прода —
установить russian_trusted_root_ca.cer в хранилище доверия и включить проверку.
"""
import time
from typing import List, Dict
from uuid import uuid4

import httpx

from app.config import settings


class GigaChatError(RuntimeError):
    pass


class GigaChatClient:
    def __init__(self):
        self.enabled = bool(settings.gigachat_api_key)
        self.scope = settings.gigachat_scope
        self.oauth_url = settings.gigachat_oauth_url
        self.base_url = settings.gigachat_base_url
        self.verify_ssl = settings.gigachat_verify_ssl
        self._token: str = ""
        self._token_exp: float = 0.0

    def _get_token(self) -> str:
        """OAuth2: Authorization key → access token (кэшируем до истечения)."""
        if self._token and time.time() < self._token_exp - 30:
            return self._token
        resp = httpx.post(
            self.oauth_url,
            headers={
                "Authorization": f"Basic {settings.gigachat_api_key}",
                "RqUID": str(uuid4()),
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            data={"scope": self.scope},
            verify=self.verify_ssl,
            timeout=30,
        )
        if resp.status_code != 200:
            raise GigaChatError(f"OAuth GigaChat: HTTP {resp.status_code}")
        data = resp.json()
        self._token = data["access_token"]
        # expires_at — epoch в миллисекундах
        exp = data.get("expires_at", 0) / 1000.0
        self._token_exp = exp if exp > 1e12 else time.time() + 1500
        return self._token

    def chat(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Один запрос chat/completions, возвращает текст ответа модели."""
        if not self.enabled:
            raise GigaChatError("GigaChat не настроен: нет GIGACHAT_API_KEY")
        token = self._get_token()
        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={
                "model": settings.gigachat_model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": temperature,
            },
            verify=self.verify_ssl,
            timeout=90,
        )
        if resp.status_code != 200:
            raise GigaChatError(f"chat/completions: HTTP {resp.status_code}")
        data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise GigaChatError(f"Неожиданный ответ GigaChat: {exc}") from exc

    def chat_messages(self, messages: List[Dict[str, str]], temperature: float = 0.2) -> str:
        """Вариант с произвольным списком сообщений (для диалогов/LangGraph)."""
        if not self.enabled:
            raise GigaChatError("GigaChat не настроен: нет GIGACHAT_API_KEY")
        token = self._get_token()
        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={
                "model": settings.gigachat_model,
                "messages": messages,
                "temperature": temperature,
            },
            verify=self.verify_ssl,
            timeout=90,
        )
        if resp.status_code != 200:
            raise GigaChatError(f"chat/completions: HTTP {resp.status_code}")
        return resp.json()["choices"][0]["message"]["content"]


gigachat = GigaChatClient()

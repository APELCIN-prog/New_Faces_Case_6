"""Ограничение частоты запросов к API полисов."""

from slowapi import Limiter
from slowapi.util import get_remote_address

# shortcut: счётчики локальны для процесса; при нескольких воркерах нужно общее хранилище.
policy_limiter = Limiter(key_func=get_remote_address)
POLICY_RATE_LIMIT = "30/minute"

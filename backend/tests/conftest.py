"""Фикстуры и изоляция окружения для автотестов."""
import os

# Изолируем pytest от локального .env, чтобы юнит-тесты не ходили в реальный GigaChat API
os.environ.setdefault("GIGACHAT_API_KEY", "")

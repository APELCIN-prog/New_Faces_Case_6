# Архитектура демо

```
PDF/TXT ──► /policy/parse (pypdf) ──► текст
              │
              ▼
        /policy/analyze ──► [если GIGACHAT_API_KEY] llm_extract (GigaChat, JSON)
              │                    └─ ошибка/нет ключа → extractor (rules)
              ▼
        coverage + exclusions (+ «перевод на человеческий» — пишет модель)
              │
              ▼
        /policy/simulate (5 событий) ◄─ категории из фиксированного перечня
              │
              ▼
        /policy/audit ◄── data/base_rules.json (публичные правила)
              │
              ▼
        фронт (frontend/index.html): исключения, симуляция, дыры, калькуляторы
```

## Слои

- **backend/app/api/** — FastAPI-роуты, валидация Pydantic, HTTP-контракты.
- **backend/app/services/** — доменная логика: extractor (rule-based),
  llm_extract (извлечение через GigaChat), gigachat (клиент API),
  translator, simulator, auditor.
- **backend/app/ml/** — контракт будущей ML-модели каско (п.1 дорожной карты).
- **backend/app/config.py** — флаги всех 4 будущих фич (по умолчанию выключены).
- **frontend/index.html** — демо-страница без сборки, раздаётся FastAPI.

## GigaChat

- Переменные окружения: `GIGACHAT_API_KEY` (обязателен для LLM-режима),
  опционально `GIGACHAT_SCOPE`, `GIGACHAT_MODEL`, `GIGACHAT_BASE_URL`,
  `GIGACHAT_OAUTH_URL`, `GIGACHAT_VERIFY_SSL`.
- Анализ (`/policy/analyze`): если ключ задан — модель возвращает строгий JSON
  (покрытия + исключения + человеческий перевод), категории клэмпятся в
  фиксированный перечень, чтобы симуляция и аудит работали без изменений.
- Без ключа или при ошибке API — детерминированный rule-based фолбэк,
  в ответе поле `note` объясняет причину.

## Принципы

1. **Демо-фолбэк**: без GigaChat всё работает rule-based (`extraction_mode: "rules"`).
2. **Точки расширения помечены**: заглушка каско (501+контракт), подсказки
   в ошибках валидации со ссылкой на docs/features-roadmap.md.
3. **Тесты как самотест кейса**: pytest прогоняет весь пайплайн на
   data/sample_policy.txt (свой полис) и базе публичных правил.
4. **Безопасность (Александр)**: ограничение размера текста (200k), никакой
   персональной нагрузки не сохраняем, CORS — только на демо; при выходе в
   прод — белый список доменов и загрузка файлов по magic bytes.

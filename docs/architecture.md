# Архитектура демо

```
PDF/TXT ──► /policy/parse (pypdf) ──► текст
              │
              ▼
        /policy/analyze ──► extractor (rules | GigaChat) ──► coverage + exclusions
              │                                                  │
              ▼                                                  ▼
        translator («человеческий»)                    /policy/simulate (5 событий)
              │
              ▼
        /policy/audit ◄── data/base_rules.json (публичные правила)
              │
              ▼
        фронт (frontend/index.html): исключения, симуляция, дыры, калькуляторы
```

## Слои

- **backend/app/api/** — FastAPI-роуты, валидация Pydantic, HTTP-контракты.
- **backend/app/services/** — доменная логика: extractor, translator,
  simulator, auditor, llm (точка подключения GigaChat + LangGraph).
- **backend/app/ml/** — контракт будущей ML-модели каско (п.1 дорожной карты).
- **backend/app/config.py** — флаги всех 4 будущих фич (по умолчанию выключены).
- **frontend/index.html** — демо-страница без сборки, раздаётся FastAPI.

## Принципы

1. **Демо-фолбэк**: без GigaChat всё работает rule-based (`extraction_mode: "rules"`).
2. **Точки расширения помечены**: заглушка каско (501+контракт), подсказки
   в ошибках валидации со ссылкой на docs/features-roadmap.md.
3. **Тесты как самотест кейса**: pytest прогоняет весь пайплайн на
   data/sample_policy.txt (свой полис) и базе публичных правил.
4. **Безопасность (Александр)**: ограничение размера текста (200k), никакой
   персональной нагрузки не сохраняем, CORS — только на демо; при выходе в
   прод — белый список доменов и загрузка файлов по magic bytes.

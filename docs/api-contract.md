# API-контракт демо (v1)

Базовый путь: `/api/v1`. Полный Swagger: `/docs` при запущенном сервере.

## Разбор полиса

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| GET | `/health` | — | `{status, demo_mode, extraction_mode}` |
| POST | `/policy/parse` | multipart `file` (PDF/TXT) **или** form `text` | `{chars, sentences, text_preview}` |
| POST | `/policy/analyze` | `{text}` | `{coverage[], exclusions[{id, original, category, human}], extraction_mode: rules\|llm, note}` |
| POST | `/policy/simulate` | `{text, event_key?}` | `5 × {event_key, title, verdict: paid\|denied\|hole, reason}` |
| POST | `/policy/audit` | `{text}` | `{missing_coverage[{category, title}], holes_note}` |

События симуляции (5, со слайда кейса): `crash_at_fault`, `theft`,
`nature`, `drunk_crash`, `glass_no_crash`.

## Калькулятор

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| GET | `/calculator/features` | — | 4 пункта дорожной карты `{id, title, status, owner, doc}` |
| POST | `/calculator/osago` | `{age, experience_years, region, power_hp, accident_free_years, make, plate, sts_number}` | `{total, breakdown{base_tariff, kt, kbm, kvos, km, total}, note}` |
| POST | `/calculator/casco` | — | **501** `{planned: true, message, contract}` — до внедрения п.1 |

### Точки будущих изменений (4 фичи, docs/features-roadmap.md)

- П.2: `make`/`plate` станут опциональными при флагах `ALLOW_UNKNOWN_MAKE`/`ALLOW_NO_PLATE`.
- П.3: `MIN_DRIVER_AGE` 18 → 16.
- П.4: `sts_number` станет опциональным при флаге `ALLOW_MISSING_STS` (+ поле `is_new_vehicle`).
- П.1: `casco` начнёт возвращать `200 {premium_rub, confidence, model_version}`.

Ошибки валидации — `400` с `detail`, который объясняет ограничение и
ссылается на дорожную карту. Нет 500 на некорректный ввод.

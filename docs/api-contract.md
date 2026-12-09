# API-контракт демо (v1)

Базовый путь: `/api/v1`. Полный Swagger: `/docs` при запущенном сервере.

## Разбор полиса

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| GET | `/health` | — | `{status, demo_mode, extraction_mode}` |
| GET | `/policy/sample` | — | `{text}` |
| POST | `/policy/parse` | multipart `file` (PDF/TXT, ≤ 10 МБ) **или** form `text` (20..200 000 симв.) | `{chars, sentences, text_preview, text}` |
| POST | `/policy/analyze` | `{text}` (20..200 000 симв.) | `{coverage[], exclusions[{id, original, category, human}], extraction_mode: rules\|llm, note}` |
| POST | `/policy/simulate` | `{text, event_key?}` (20..200 000 симв.) | `1..5 × {event_key, title, verdict: paid\|denied\|hole, reason}` |
| POST | `/policy/audit` | `{text}` (20..200 000 симв.) | `{missing_coverage[{category, title}], holes_note}` |

События симуляции (5, со слайда кейса): `crash_at_fault`, `theft`,
`nature`, `drunk_crash`, `glass_no_crash`.

Ошибки валидации и лимитов:
- `429` — превышено 30 запросов в минуту на один IP и эндпоинт `/policy/*`. Счётчики хранятся в памяти процесса.
- `422` — пустой/короткий текст (`< 20` непробельных символов), неизвестный `event_key`, неподдерживаемый формат файла, битый/зашифрованный PDF или PDF-скан без текстового слоя (подсказка про OCR вне скоупа демо).
- `413` — файл `> 10 МБ` или текст в `/policy/parse` `> 200 000` символов (на JSON-эндпоинтах превышение `max_length=200_000` возвращает `422`).
- Нет `500` на некорректный пользовательский ввод.

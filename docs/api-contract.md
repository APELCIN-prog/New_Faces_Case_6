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
| POST | `/policy/compare` | `{text_a, text_b, label_a?, label_b?}` (`text_*`: 20..200 000 симв.) | `{label_a, label_b, categories[{category, title, policy_a_status, policy_b_status, policy_a_exclusions[], policy_b_exclusions[], winner: a\|b\|equal, verdict}], a_worse_in[], b_worse_in[], summary, extraction_mode: rules\|llm, note}` |
| POST | `/policy/report` | `{text}` (20..200 000 симв.) | PDF-файл `insurance-audit-report.pdf`: покрытие, исключения, симуляция, дыры, справедливая цена |
| POST | `/policy/generate` | `{car_value, premium, franchise?}` | PDF-файл `policy_meridian_demo.pdf`: демо-полис «СК Меридиан» с вашей премией — загрузите его обратно в `/policy/parse` |

События симуляции (5, со слайда кейса): `crash_at_fault`, `theft`,
`nature`, `drunk_crash`, `glass_no_crash`.

## Калькулятор ОСАГО (Тимофей)

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| POST | `/calc/osago` | `{city, horsepower, unrestricted?, age?, experience?, kbm_class?, months?}` | `{coefficients{KT, KBM, KVS, KO, KM, KS}, prices{min_price, typical_price, max_price}, note}` |

Формула (п. 14 прил. 4 к № 7204-У): премия = ТБ × КТ × КБМ × КВС ×
КО × КМ × КС — без потолка премии и коэффициента нарушений КН (оба
отменены вместе с № 6007-У). Тарифы ЦБ: № 7204-У (в силе с 09.12.2025),
КТ-таблица с изм. № 7349-У (с 22.06.2026); коридор ТБ 1399–8665 ₽;
вилка цен = границы коридора, typical — середина (5032 ₽). КТ-таблица:
`data/osago_kt.csv` (361 строка).

Поля: `unrestricted=true` → КВС не применяется, КО = 3,16 (тогда
`age`/`experience` не нужны); `kbm_class` — класс бонус-малус `"M"` или
`"0".."13"` (новичок — `"3"`); `months` 3..12; `city` — город или,
для омонимов, ключ целиком: «Амурская область: Благовещенск».

Ошибки: `422` — неизвестный город, город-омоним без региона, стаж
больше `age − 18` (права категории B с 18 лет), неизвестный
`kbm_class`; тоже попадает под `429` лимита 30/мин.

## КАСКО и PDF (Тимофей)

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| POST | `/calc/kasko` | `{car_value, franchise?, actual_premium?}` | `{rates{min_rate, typical_rate, max_rate}, prices{min_price, typical_price, max_price}, verdict?, note}` |

Эвристика (до CatBoost): среднерыночный коридор ставок КАСКО 4–7 %
годовых от страховой суммы, франшиза пропорционально снижает ставку
(макс. −20 %). `actual_premium` → вердикт: `overpaid` (премия ≥ 1,25×
типичной), `market`, `suspiciously_cheap` (≤ 0,75× — проверьте покрытие).
Честная оговорка про эвристику приходит в поле `note` каждого ответа.

Демо-цикл «не дай себя надуть»: `/calc/kasko` → `/policy/generate`
(полис с вашей премией) → загрузить PDF в `/policy/parse` → `/policy/report`
покажет и переплату, и дыры покрытия.

Ошибки валидации и лимитов:
- `429` — превышено 30 запросов в минуту на один IP и эндпоинт `/policy/*`. Счётчики хранятся в памяти процесса.
- `422` — пустой/короткий текст (`< 20` непробельных символов), неизвестный `event_key`, неподдерживаемый формат файла, битый/зашифрованный PDF или PDF-скан без текстового слоя (подсказка про OCR вне скоупа демо).
- `413` — файл `> 10 МБ` или текст в `/policy/parse` `> 200 000` символов (на JSON-эндпоинтах превышение `max_length=200_000` возвращает `422`).
- Нет `500` на некорректный пользовательский ввод.

# API-контракт демо (v1)

Базовый путь: `/api/v1`. Полный Swagger: `/docs` при запущенном сервере.

## Разбор полиса

| Метод | Путь | Вход | Выход |
|---|---|---|---|
| GET | `/health` | — | `{status, demo_mode, extraction_mode}` |
| GET | `/policy/sample` | `policy` — `strakhgarant`, `meridian`, `pulse` или `ritm` | `{text}` |
| POST | `/policy/parse` | multipart `file` (PDF/TXT, ≤ 10 МБ) **или** form `text` (20..200 000 симв.) | `{chars, sentences, text_preview, text}` |
| POST | `/policy/analyze` | `{text}` (20..200 000 симв.) | `{coverage[], exclusions[{id, original, category, human}], extraction_mode: rules\|llm, note}` |
| POST | `/policy/simulate` | `{text, event_key?, question?}` (`text`: 20..200 000 симв., `question`: 3..500 симв.) | `1..5 × {event_key, title, verdict: paid\|denied\|hole, reason, quote?, quote_verified?, confidence?, extraction_mode?, note?}` |
| POST | `/policy/audit` | `{text}` (20..200 000 симв.) | `{missing_coverage[{category, title}], holes_note, rag_findings[{topic, status: hole\|conflict\|aligned, verdict, source, section, url, quote, quote_verified}], verified_count, rejected_hallucinations, audit_mode, note}` |
| POST | `/policy/score` | `{text}` (20..200 000 симв.) | `{score: 1..10, max_score: 10, level: good\|warning\|bad, verdict: берите\|есть риски\|не советуем, breakdown{coverage_penalty, exclusions_penalty, price_penalty, coverage_note, exclusions_note, price_note}, deductions[{source, severity, points, category?, reason}], premium_comparison, extraction_mode, note}` |
| POST | `/policy/compare` | `{text_a, text_b, label_a?, label_b?}` (`text_*`: 20..200 000 симв.) | `{label_a, label_b, categories[{category, title, policy_a_status, policy_b_status, policy_a_exclusions[], policy_b_exclusions[], winner: a\|b\|equal, verdict}], a_worse_in[], b_worse_in[], summary, extraction_mode: rules\|llm, note}` |
| POST | `/policy/report` | `{text}` (20..200 000 симв.) | PDF-файл `insurance-audit-report.pdf`: покрытие, исключения, симуляция, дыры + сверка с корпусом правил (RAG), справедливая цена |
| POST | `/policy/generate` | `{car_value, premium, franchise?}` | PDF-файл `policy_meridian_demo.pdf`: демо-полис «СК Меридиан» с вашей премией — загрузите его обратно в `/policy/parse` |

События симуляции для автополиса: `crash_at_fault`, `theft`,
`nature`, `drunk_crash`, `glass_no_crash`. Если передано поле `question`
(кастомный вопрос свободным текстом, например «а если я сам поцарапал?»),
возвращается список из одного элемента с `event_key: "custom_question"`,
дословной цитатой из полиса `quote` и флагом обратной анти-галлюцинационной
проверки `quote_verified`. Одновременно передать `event_key` и `question`
нельзя — `422`.

Оценка полиса `/policy/score` считается строго **детерминированной формулой**
(не через LLM): старт 10 → вычеты за дыры покрытия по severity → вычеты за
исключения сверх нормы → вычет за переплату по `calculator.compare_premium`.
Границы карточки UI: `8–10` (`good`, «берите»), `5–7` (`warning`, «есть риски»),
`1–4` (`bad`, «не советуем»).

## ДМС

Вид полиса определяется по тексту. Для ДМС используются восемь групп услуг
из `data/base_rules.json` и правила `app/dms.py`. Запросы не требуют GigaChat.

- `/policy/analyze` и `/policy/audit` возвращают `services[]`. У каждой услуги
  есть `category`, `title`, `quotes`, признак ограничения `limited` и статус
  `covered`, `excluded`, `missing` или `conditional` для неоднозначного условия.
- `/policy/score` возвращает `product=dms`. За неподтверждённую или исключённую
  амбулаторную помощь из 10 вычитается 2, за другие группы по 1. Если нет
  распознанных условий, значения score и level равны null. Для ДМС verdict всегда равен null. Цена не оценивается.
- `/policy/simulate` поддерживает `dental`, `imaging`, `home_visit`,
  `hospital`, `telemedicine` или вопрос об одной группе услуг.
- `/policy/compare` добавляет в каждую строку `service_a`, `service_b` и `differs`.
  Различие формулировок ограничений само по себе не определяет победителя.
  Смешанные виды страхования и программы ДМС без распознанных условий дают 422.
- `/policy/report` формирует PDF с оценкой, условиями и ситуациями по ДМС.

## Аудит автополиса

Аудит `/policy/audit` объединяет эталон `data/base_rules.json` и граф
LangGraph по базе ChromaDB (`data/rules_raw/`): `retrieve → extract → verify → verdict`.
Узел `verify` отбрасывает любые неподтверждённые цитаты (`rejected_hallucinations`).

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
| POST | `/calc/kasko` | `{car_value, franchise?, actual_premium?, car_age_years?, driver_experience_years?, region? (Москва\|Санкт-Петербург\|Екатеринбург\|Другой регион), alarm?}` | `{rates? (только эвристика), prices{min_price, typical_price, max_price}, verdict?, note}` |

Два режима. **CatBoost** (Артём): если передан хоть один модельный
параметр (`car_age_years` и др.) — типичную цену считает модель
(`data/casco_model.joblib`, синтетический датасет, MAPE 4,2% на тесте),
коридор ±20%, недостающие модельные поля берутся по умолчанию
(3 года / 10 лет стажа / «Другой регион» / без сигнализации);
`rates` в ответе отсутствует. **Эвристика**: без модельных параметров —
коридор ставок 4–7 % годовых от суммы, франшиза снижает ставку
(макс. −20 %). Режим всегда указан в поле `note`.
`actual_premium` → вердикт: `overpaid` (≥ 1,25× типичной), `market`,
`suspiciously_cheap` (≤ 0,75× — проверьте покрытие). Если модель
недоступна (нет joblib/catboost), автоматически включается эвристика.

Маршрут `/policy/generate` сохранён для совместимости со старыми клиентами. В интерфейсе сайта генератора нет.

Ошибки валидации и лимитов:
- `429` — превышено 30 запросов в минуту на один IP и эндпоинт `/policy/*`. Счётчики хранятся в памяти процесса.
- `422` — пустой/короткий текст (`< 20` непробельных символов), неизвестный `event_key`, неподдерживаемый формат файла, битый/зашифрованный PDF или PDF-скан без текстового слоя (подсказка про OCR вне скоупа демо).
- `413` — файл `> 10 МБ` или текст в `/policy/parse` `> 200 000` символов (на JSON-эндпоинтах превышение `max_length=200_000` возвращает `422`).
- Нет `500` на некорректный пользовательский ввод.

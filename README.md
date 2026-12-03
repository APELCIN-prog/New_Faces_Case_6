# New Faces — Case 6 «Страховой разбор»

Демо-вариант кейса Insurtech (Сбер × УрФУ ИРИТ-РТФ):

**Боль** — полис написан «юридическим языком», про исключения клиент узнаёт
в момент отказа в выплате, сравнить полисы без эксперта нельзя.

**Решение (baseline)**: Полис PDF → извлечение условий → «перевод на
человеческий» → симуляция «что если» по 5 событиям + агент-аудитор «дыр»,
который сравнивает полис с базой публичных правил.

## Быстрый старт

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload
```

- Демо-фронт: <http://127.0.0.1:8000/>
- Swagger: <http://127.0.0.1:8000/docs>
- Самотест: `pytest` из папки `backend/`

Демо работает полностью офлайн: без ключа GigaChat извлечение условий
идёт rule-based (`extraction_mode: "rules"`). Для включения LLM-анализа
задайте переменную окружения `GIGACHAT_API_KEY` (Authorization key из
СБера) — тогда `/api/v1/policy/analyze` уходит в GigaChat
(`extraction_mode: "llm"`); при сбое API — автоматический фолбэк на правила.

## Состав демо

| Часть | Где | Что умеет |
|---|---|---|
| Парсер PDF | `backend/app/api/routes_policy.py` + pypdf | `/api/v1/policy/parse` |
| Извлечение исключений + «перевод на человеческий» | `backend/app/services/extractor.py` (rules), `llm_extract.py` (GigaChat) | `/api/v1/policy/analyze` |
| Симуляция «что если» (5 событий) | `backend/app/services/simulator.py` | `/api/v1/policy/simulate` |
| Аудитор «дыр» | `backend/app/services/auditor.py` + `data/base_rules.json` | `/api/v1/policy/audit` |
| Калькулятор ОСАГО (демо-тариф) | `backend/app/api/routes_calculator.py` | `/api/v1/calculator/osago` |
| Калькулятор каско (заглушка под ML) | `backend/app/ml/casco_predictor.py` | `/api/v1/calculator/casco` → `501 + контракт` |
| Демо-фронт | `frontend/index.html` | разбор полиса, симуляция, аудит, ОСАГО |
| Тесты | `backend/tests/test_demo.py` | самотест пайплайна |
| ТЗ кейса | `docs/tz.md` | ФТ/НФТ, метрики приёмки, вехи |

## Команда и роли

| Кто | Роль |
|---|---|
| Глеб | тимлид, фронтенд |
| Дима | ревьюер, аналитик, дизайнер |
| Тимофей | бэкенд |
| Иван | бэкенд |
| Александр | кибербезопасность |
| Артём | ML-инженер |

## Дорожная карта (4 фичи — пока НЕ реализованы)

1. **Каско по нейросети**: датасеты + обучение. План — `docs/ml-plan.md`, контракт уже зафиксирован.
2. **Расчёт без марки/без номера** на калькуляторе.
3. **ОСАГО с 16 лет**.
4. **ОСАГО для ТС, не стоявшего на учёте (без СТС)**.

Что где менять при внедрении: `docs/features-roadmap.md`.
Валидация кейса (метрики со слайда): `docs/qa-validation.md`.

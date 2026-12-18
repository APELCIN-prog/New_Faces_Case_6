"""Pydantic-схемы демо-API. Контракт: docs/api-contract.md."""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

MAX_POLICY_TEXT_LEN = 200_000
MIN_POLICY_TEXT_LEN = 20
DMS_EVENTS = {"dental", "imaging", "home_visit", "hospital", "telemedicine"}
VALID_SIMULATION_EVENTS = DMS_EVENTS | {
    "crash_at_fault",
    "theft",
    "nature",
    "drunk_crash",
    "glass_no_crash",
}


# ---------- Полис ----------
# TODO(@sync: Глеб — в docs/api-contract.md для GET /api/v1/health указано поле demo_mode, которого нет в app/main.py; согласовать без правки main.py вне зоны анализа)

class Exclusion(BaseModel):
    id: int
    original: str = Field(description="Фрагмент полиса «юридическим языком»")
    category: str
    human: str = Field(description="«Перевод на человеческий»")


class CoverageItem(BaseModel):
    category: str
    title: str


CategoryStatus = Literal["covered", "excluded", "missing", "conditional"]


class MedicalService(CoverageItem):
    status: CategoryStatus
    quotes: List[str]
    limited: bool


class PolicyAnalysis(BaseModel):
    services: Optional[List[MedicalService]] = None
    coverage: List[CoverageItem]
    exclusions: List[Exclusion]
    extraction_mode: str = Field(description="rules — демо-фолбэк, llm — GigaChat")
    note: str = Field(default="", description="Замечание пайплайна (например, о фолбэке)")


class PolicyTextRequest(BaseModel):
    # @security-review: Саня — лимит 200 000 символов (ФТ-1.2, НФТ-4) на всех JSON-эндпоинтах анализа
    text: str = Field(
        min_length=MIN_POLICY_TEXT_LEN,
        max_length=MAX_POLICY_TEXT_LEN,
        description="Текст полиса (или распознанный PDF), от 20 до 200 000 символов",
    )

    @field_validator("text")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < MIN_POLICY_TEXT_LEN:
            raise ValueError("Текст полиса слишком короткий (минимум 20 непробельных символов)")
        return stripped


class SimulateRequest(PolicyTextRequest):
    event_key: Optional[str] = None
    question: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Свободный вопрос клиента к полису (если передан — отвечает по тексту полиса с цитатой)",
    )

    @field_validator("event_key")
    @classmethod
    def validate_event_key(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in VALID_SIMULATION_EVENTS:
            allowed = ", ".join(sorted(VALID_SIMULATION_EVENTS))
            raise ValueError(f"Неизвестный event_key '{value}'. Допустимые значения: {allowed}")
        return value

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 3:
            raise ValueError("Вопрос слишком короткий (минимум 3 непробельных символа)")
        return stripped


class SimulationResult(BaseModel):
    product: Optional[str] = None
    event_key: str
    title: str
    verdict: str  # paid | denied | hole
    reason: str
    quote: str = Field(default="", description="Дословная цитата пункта полиса (для кастомного вопроса)")
    quote_verified: bool = Field(
        default=False,
        description="Подтверждено ли дословное совпадение цитаты с исходным текстом полиса",
    )
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    extraction_mode: Optional[str] = Field(default=None, description="rules | llm (для кастомного вопроса)")
    note: str = Field(default="", description="Замечание пайплайна")


class RagAuditFinding(BaseModel):
    topic: str = Field(description="Проверяемый аспект договора (например, франшиза, срок выплаты, сколы)")
    status: Literal["hole", "conflict", "aligned"] = Field(
        description="hole — в полисе пробел, conflict — полис жёстче/хуже нормы корпуса, aligned — соответствует"
    )
    verdict: str = Field(description="Пояснение сравнения с пометкой о тематическом пересказе корпуса")
    source: str = Field(description="Источник из шапки файла data/rules_raw/")
    section: str = Field(description="Раздел/пункт нормативного документа")
    url: str = Field(default="", description="Прямая ссылка на первоисточник")
    quote: str = Field(description="Фрагмент из чанка корпуса, прошедший анти-галлюцинационный шаг verify")
    quote_verified: bool = Field(default=True, description="Результат проверки дословного совпадения на шаге verify")


class AuditResult(BaseModel):
    services: Optional[List[MedicalService]] = None
    missing_coverage: List[CoverageItem]
    holes_note: str
    rag_findings: List[RagAuditFinding] = Field(
        default_factory=list,
        description="Находки сверки с нормативным корпусом через LangGraph (retrieve → extract → verify → verdict)",
    )
    verified_count: int = Field(default=0, description="Число находок, подтверждённых на шаге verify")
    rejected_hallucinations: int = Field(
        default=0,
        description="Число отброшенных на шаге verify неподтверждённых цитат",
    )
    audit_mode: str = Field(
        default="langgraph_rules",
        description="langgraph_llm | langgraph_rules | base_rules_fallback",
    )
    note: str = Field(default="", description="Замечание пайплайна аудита")


ScoreSeverity = Literal["high", "medium", "low"]
ScoreSource = Literal["coverage", "exclusions", "price"]
ScoreLevel = Literal["good", "warning", "bad"]
ScoreVerdict = Literal["берите", "есть риски", "не советуем"]


class ScoreDeduction(BaseModel):
    source: ScoreSource
    severity: ScoreSeverity
    points: int = Field(lt=0, description="Вычет баллов (отрицательное целое число)")
    category: Optional[str] = None
    reason: str = Field(description="Человеческое пояснение вычета (например: «−2: нет покрытия при стихии»)")


class ScoreBreakdown(BaseModel):
    coverage_penalty: int = Field(ge=0, description="Суммарный штраф за дыры покрытия")
    exclusions_penalty: int = Field(ge=0, description="Суммарный штраф за исключения сверх нормы")
    price_penalty: int = Field(ge=0, description="Штраф за переплату по калькулятору")
    coverage_note: str
    exclusions_note: str
    price_note: str


class PolicyScoreResult(BaseModel):
    product: str = "casco"
    score: Optional[int] = Field(ge=1, le=10, description="Детерминированная оценка полиса от 1 до 10")
    max_score: int = 10
    level: Optional[ScoreLevel] = Field(description="good (8–10) | warning (5–7) | bad (1–4)")
    verdict: Optional[ScoreVerdict] = Field(description="8–10 «берите», 5–7 «есть риски», 1–4 «не советуем»")
    breakdown: ScoreBreakdown
    deductions: List[ScoreDeduction]
    premium_comparison: dict = Field(description="Детали сверки премии из calculator.compare_premium(text)")
    extraction_mode: str = Field(description="Режим извлечения условий; сама формула оценки всегда детерминированная")
    note: str = Field(default="")


ComparisonWinner = Literal["a", "b", "equal"]


class PolicyCompareRequest(BaseModel):
    text_a: str = Field(
        min_length=MIN_POLICY_TEXT_LEN,
        max_length=MAX_POLICY_TEXT_LEN,
        description="Текст первого полиса (A), от 20 до 200 000 символов",
    )
    text_b: str = Field(
        min_length=MIN_POLICY_TEXT_LEN,
        max_length=MAX_POLICY_TEXT_LEN,
        description="Текст второго полиса (B), от 20 до 200 000 символов",
    )
    label_a: str = Field(
        default="Полис A",
        min_length=1,
        max_length=80,
        description="Короткое название первого полиса для вердиктов",
    )
    label_b: str = Field(
        default="Полис B",
        min_length=1,
        max_length=80,
        description="Короткое название второго полиса для вердиктов",
    )

    @field_validator("text_a", "text_b")
    @classmethod
    def validate_non_blank_policy_texts(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < MIN_POLICY_TEXT_LEN:
            raise ValueError("Текст полиса слишком короткий (минимум 20 непробельных символов)")
        return stripped

    @field_validator("label_a", "label_b")
    @classmethod
    def validate_non_blank_labels(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Название полиса не может быть пустым")
        return stripped


class CategoryComparisonItem(BaseModel):
    differs: Optional[bool] = None
    service_a: Optional[MedicalService] = None
    service_b: Optional[MedicalService] = None
    category: str
    title: str
    policy_a_status: CategoryStatus
    policy_b_status: CategoryStatus
    policy_a_exclusions: List[Exclusion] = Field(default_factory=list)
    policy_b_exclusions: List[Exclusion] = Field(default_factory=list)
    winner: ComparisonWinner = Field(description="a — первый полис лучше, b — второй лучше, equal — одинаково")
    verdict: str = Field(description="Пояснение сравнения по категории простым языком")


class PolicyCompareResult(BaseModel):
    label_a: str
    label_b: str
    categories: List[CategoryComparisonItem]
    a_worse_in: List[str] = Field(description="Пункты, по которым полис A уступает полису B")
    b_worse_in: List[str] = Field(description="Пункты, по которым полис B уступает полису A")
    summary: str = Field(description="Итоговый вывод сравнения двух полисов")
    extraction_mode: str = Field(description="rules — демо-фолбэк, llm — GigaChat")
    note: str = Field(default="", description="Замечание пайплайна (например, о фолбэке)")


# ---------- Калькулятор ОСАГО (Тимофей) ----------


class OsagoCalcRequest(BaseModel):
    city: str = Field(min_length=2, max_length=100, description="Город прописки собственника")
    horsepower: int = Field(gt=0, le=2000, description="Мощность двигателя, л.с.")
    unrestricted: bool = Field(default=False, description="Полис без ограничений (КВС не применяется)")
    age: Optional[int] = Field(default=None, ge=18, le=99, description="Возраст водителя, полных лет")
    experience: Optional[int] = Field(default=None, ge=0, le=81, description="Водительский стаж, полных лет")
    kbm_class: str = Field(default="3", description='Класс бонус-малус: "M" или "0".."13"')
    months: int = Field(default=12, ge=3, le=12, description="Период использования, месяцев")


class OsagoCoefficients(BaseModel):
    KT: float
    KBM: float
    KVS: Optional[float]
    KO: float
    KM: float
    KS: float


class OsagoPrices(BaseModel):
    min_price: int
    typical_price: int
    max_price: int


class OsagoCalcResult(BaseModel):
    coefficients: OsagoCoefficients
    prices: OsagoPrices
    note: str = Field(default="", description="Справедливая вилка по коридору базовой ставки ТБ")


# ---------- КАСКО и генератор полиса (Тимофей) ----------


class KaskoCalcRequest(BaseModel):
    car_value: int = Field(gt=10_000, le=50_000_000, description="Страховая сумма (стоимость ТС), ₽")
    franchise: int = Field(default=0, ge=0, le=5_000_000, description="Безусловная франшиза, ₽")
    actual_premium: Optional[int] = Field(default=None, gt=0, description="Премия из полиса — для вердикта о переплате")
    car_age_years: Optional[int] = Field(default=None, ge=0, le=30, description="Возраст ТС, лет — включает CatBoost-оценку")
    driver_experience_years: Optional[int] = Field(default=None, ge=0, le=70, description="Стаж водителя, лет")
    region: Optional[Literal["Москва", "Санкт-Петербург", "Екатеринбург", "Другой регион"]] = Field(
        default=None, description="Регион")
    alarm: Optional[bool] = Field(default=None, description="Противоугонная сигнализация")


class KaskoRates(BaseModel):
    min_rate: float = Field(description="Доля страховой суммы, минимальная")
    typical_rate: float
    max_rate: float


class KaskoCalcResult(BaseModel):
    rates: Optional[KaskoRates] = Field(default=None, description="Заполняется только в режиме эвристики")
    prices: OsagoPrices
    verdict: Optional[str] = Field(default=None, description="overpaid | market | suspiciously_cheap (если передана actual_premium)")
    note: str


# ---------- ДМС (Артём: ML-модель, контракт по образцу КАСКО) ----------


class DmsCalcRequest(BaseModel):
    age_years: int = Field(ge=18, le=75, description="Возраст застрахованного, лет")
    gender: Literal["м", "ж"] = Field(description="Пол")
    region: Literal["Москва", "Санкт-Петербург", "Екатеринбург", "Другой регион"] = Field(
        description="Регион обслуживания")
    program: Literal["базовая", "стандартная", "расширенная", "премиум"] = Field(
        description="Программа покрытия")
    chronic_count: int = Field(default=0, ge=0, le=3, description="Число хронических заболеваний")
    sport: bool = Field(default=False, description="Активный спорт")
    actual_premium: Optional[int] = Field(default=None, gt=0, le=10_000_000,
                                           description="Премия из полиса ДМС — для вердикта о переплате")


class DmsCalcResult(BaseModel):
    rates: Optional[KaskoRates] = Field(default=None, description="Всегда None: ДМС считается моделью, не долей от суммы")
    prices: OsagoPrices
    verdict: Optional[str] = Field(default=None, description="overpaid | market | suspiciously_cheap (если передана actual_premium)")
    note: str


class GeneratePolicyRequest(BaseModel):
    car_value: int = Field(gt=10_000, le=50_000_000, description="Страховая сумма, ₽")
    premium: int = Field(gt=0, le=10_000_000, description="Страховая премия, ₽ — впишем в реквизиты")
    franchise: int = Field(default=20_000, ge=0, le=5_000_000, description="Безусловная франшиза, ₽")


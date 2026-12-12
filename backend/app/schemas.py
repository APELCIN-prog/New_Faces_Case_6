"""Pydantic-схемы демо-API. Контракт: docs/api-contract.md."""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

MAX_POLICY_TEXT_LEN = 200_000
MIN_POLICY_TEXT_LEN = 20
VALID_SIMULATION_EVENTS = {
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


class PolicyAnalysis(BaseModel):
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

    @field_validator("event_key")
    @classmethod
    def validate_event_key(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in VALID_SIMULATION_EVENTS:
            allowed = ", ".join(sorted(VALID_SIMULATION_EVENTS))
            raise ValueError(f"Неизвестный event_key '{value}'. Допустимые значения: {allowed}")
        return value


class SimulationResult(BaseModel):
    event_key: str
    title: str
    verdict: str  # paid | denied | hole
    reason: str


class AuditResult(BaseModel):
    missing_coverage: List[CoverageItem]
    holes_note: str


CategoryStatus = Literal["covered", "excluded", "missing"]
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


class GeneratePolicyRequest(BaseModel):
    car_value: int = Field(gt=10_000, le=50_000_000, description="Страховая сумма, ₽")
    premium: int = Field(gt=0, le=10_000_000, description="Страховая премия, ₽ — впишем в реквизиты")
    franchise: int = Field(default=20_000, ge=0, le=5_000_000, description="Безусловная франшиза, ₽")


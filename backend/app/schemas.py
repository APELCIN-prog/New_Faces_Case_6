"""Pydantic-схемы демо-API. Контракт: docs/api-contract.md."""
from typing import List, Optional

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


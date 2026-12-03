"""Pydantic-схемы демо-API. Контракт: docs/api-contract.md."""
from typing import List, Optional

from pydantic import BaseModel, Field


# ---------- Полис ----------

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
    text: str = Field(min_length=20, description="Текст полиса (или распознанный PDF)")


class SimulateRequest(PolicyTextRequest):
    event_key: Optional[str] = None


class SimulationResult(BaseModel):
    event_key: str
    title: str
    verdict: str  # paid | denied | hole
    reason: str


class AuditResult(BaseModel):
    missing_coverage: List[CoverageItem]
    holes_note: str


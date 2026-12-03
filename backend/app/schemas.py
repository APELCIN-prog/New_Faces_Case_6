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


# ---------- Калькулятор ----------

class OsagoRequest(BaseModel):
    age: int = Field(ge=0, le=120)
    experience_years: int = Field(ge=0, le=80)
    region: str
    power_hp: int = Field(ge=1, le=1000)
    accident_free_years: int = Field(default=0, ge=0, le=20)
    make: Optional[str] = None
    plate: Optional[str] = None
    sts_number: Optional[str] = None


class OsagoBreakdown(BaseModel):
    base_tariff: int
    kt: float
    kbm: float
    kvos: float
    km: float
    total: int


class OsagoResponse(BaseModel):
    demo: bool = True
    total: int
    breakdown: OsagoBreakdown
    note: str


class RoadmapFeature(BaseModel):
    id: str
    title: str
    status: str  # planned | in_progress | done
    owner: str
    doc: str

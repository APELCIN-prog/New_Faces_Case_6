"""Тесты золотой разметки data/markup.csv (Артём, неделя 1).

Разметка — узкое место всех метрик кейса (precision ≥ 0.85 считается
по этому файлу), поэтому её целостность обязана проверяться в pytest.
"""
import csv
from pathlib import Path

from app.services.llm_extract import VALID_CATEGORIES

ROOT = Path(__file__).resolve().parents[2]
MARKUP = ROOT / "data" / "markup.csv"

POLICY_FILES = {
    "strakhgarant": "sample_policy_full.txt",
    "meridian": "sample_policy_cheap.txt",
    "demo_short": "sample_policy.txt",
}

VALID_TYPES = {"exclusion", "coverage", "neutral"}


def _load_markup():
    with open(MARKUP, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def test_markup_exists_and_in_range():
    rows = _load_markup()
    assert 30 <= len(rows) <= 50, f"ожидалось 30–50 фрагментов, получено {len(rows)}"


def test_markup_structure():
    rows = _load_markup()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "идентификаторы фрагментов должны быть уникальны"
    for r in rows:
        assert r["type"] in VALID_TYPES, r["id"]
        assert r["policy"] in POLICY_FILES, r["id"]


def test_markup_exclusions_complete():
    rows = _load_markup()
    exclusions = [r for r in rows if r["type"] == "exclusion"]
    assert len(exclusions) >= 15, "исключений должно быть не меньше 15"
    for r in exclusions:
        assert r["category"] in VALID_CATEGORIES, f"{r['id']}: категория вне перечня"
        assert r["human"].strip(), f"{r['id']}: у исключения должен быть человеческий перевод"
        assert 0.0 < float(r["confidence"]) <= 1.0, f"{r['id']}: confidence вне [0..1]"


def test_markup_coverage_has_category():
    rows = _load_markup()
    for r in rows:
        if r["type"] == "coverage":
            assert r["category"] in VALID_CATEGORIES, f"{r['id']}: у покрытия должна быть категория"


def test_markup_fragments_traceable_to_sources():
    """Каждый фрагмент обязан дословно встречаться в исходном полисе."""
    rows = _load_markup()
    sources = {
        policy: (ROOT / "data" / filename).read_text(encoding="utf-8")
        for policy, filename in POLICY_FILES.items()
    }
    for r in rows:
        assert r["fragment"] in sources[r["policy"]], (
            f"{r['id']}: фрагмент не найден в {POLICY_FILES[r['policy']]}"
        )

"""Тесты замера метрик (Артём): scripts/measure_metrics.py.

Скрипт — источник цифр для презентации, поэтому фиксируем и его работу,
и пороги целей кейса: precision ≥ 0.85, симуляция ≥ 80%, ablation ≥ +30%.
Если правки экстрактора/симулятора/аудитора уронят метрику — падает здесь.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from measure_metrics import GOALS, run  # noqa: E402


@pytest.fixture(scope="module")
def report() -> str:
    return run()


def test_report_is_markdown_with_core_metrics(report: str):
    assert report.startswith("# Метрики")
    for needle in ("Precision", "Recall", "Совпадение симуляции", "Вклад базы правил", "По полисам"):
        assert needle in report, f"в отчёте нет строки «{needle}»"


def test_extraction_precision_goal(report: str):
    """Ц1: precision извлечения исключений ≥ 0.85 (со слайда кейса)."""
    import re
    m = re.search(r"Precision извлечения исключений \| ([\d.]+)", report)
    assert m, "не нашли precision в отчёте"
    assert float(m.group(1)) >= GOALS["precision"]


def test_simulation_agreement_goal(report: str):
    """Ц2: совпадение симуляции с разметкой ≥ 80%."""
    import re
    m = re.search(r"Совпадение симуляции с разметкой \| ([\d.]+)", report)
    assert m, "не нашли совпадение симуляции в отчёте"
    assert float(m.group(1)) >= GOALS["simulation"]


def test_audit_ablation_goal(report: str):
    """Ц3: вклад базы правил в полноту дыр ≥ +30% (ablation со слайда)."""
    import re
    m = re.search(r"Вклад базы правил \|\s*\+?([\d.]+)", report)
    assert m, "не нашли ablation в отчёте"
    assert float(m.group(1)) >= GOALS["ablation_gain"]


def test_known_misses_are_documented(report: str):
    """Известные 5 пропусков «Меридиана» обязаны быть в списке FN — это вход
    для issue Ване (категория other и маркер «не застраховано»)."""
    for fragment_part in (
        "такси или в каршеринге",
        "естественный износ",
        "моральный вред",
        "не застраховано",
        "передаче управления",
    ):
        assert fragment_part in report, f"пропуск «{fragment_part}» не задокументирован"

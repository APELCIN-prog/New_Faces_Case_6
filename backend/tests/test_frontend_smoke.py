"""Страховка от issue #16: JS в index.html не тестируется pytest-ом,
но синтаксическая ошибка убивает ВСЕ обработчики разом (кнопки мёртвые).
Парсим script-блоки настоящим парсером node (есть на CI windows-latest);
свой сканер скобок писать не стали — регэкспы/шаблоны его ломают."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"


def test_index_html_js_parses():
    if shutil.which("node") is None:
        pytest.skip("node не установлен — JS-синтаксис не проверен")
    scripts = re.findall(r"<script>(.*?)</script>", INDEX.read_text(encoding="utf-8"), re.DOTALL)
    assert scripts, "script-блок не найден — разметка index.html изменилась?"

    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        for i, js in enumerate(scripts):
            f.seek(0)
            f.truncate()
            f.write(js)
            f.flush()
            result = subprocess.run(
                ["node", "--check", f.name],
                capture_output=True, text=True, timeout=30,
            )
            assert result.returncode == 0, (
                f"script #{i}: JS не парсится — кнопки на странице мертвы:\n{result.stderr}"
            )

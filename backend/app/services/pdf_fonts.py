"""Кросс-платформенные шрифты для PDF (Arial / Liberation / DejaVu).

scripts/make_policy_pdf.py берёт шрифты по путям Windows — серверным
эндпоинтам нужен лоадер, работающий на macOS/Linux/Windows.
"""
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# shortcut: кандидаты по платформам; на «экзотическом» линуксе без этих
# шрифтов /policy/report и /policy/generate вернут 500 — поставить fonts вручную
_CANDIDATES = {
    "Arial": [
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "Arial-Bold": [
        r"C:\Windows\Fonts\arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
}


def register_fonts() -> None:
    for name, candidates in _CANDIDATES.items():
        for path in candidates:
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                break
            except Exception:
                continue
        else:
            raise RuntimeError(f"Шрифт «{name}» не найден: {candidates}")

"""Генератор PDF-полиса «СК Меридиан» из data/sample_policy_cheap.txt.

Продуктовый бланк, как у крупных страховщиков: шапка с брендом,
таблица реквизитов, текст договора, подписи и печать. Запуск:

    python backend/scripts/make_policy_pdf.py

Результат: data/policy_meridian.pdf — можно загрузить в сервис
кнопкой «файл» и разобрать (pypdf читает текстовый слой).
"""
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "sample_policy_cheap.txt"
TARGET = ROOT / "data" / "policy_meridian.pdf"

GREEN = colors.HexColor("#0E7A24")
DARK = colors.HexColor("#17251D")
MUTED = colors.HexColor("#68766E")
LINE = colors.HexColor("#DCE4DD")


def register_fonts():
    fonts = {
        "Arial": r"C:\Windows\Fonts\arial.ttf",
        "Arial-Bold": r"C:\Windows\Fonts\arialbd.ttf",
    }
    for name, path in fonts.items():
        pdfmetrics.registerFont(TTFont(name, path))


def parse_source(text: str):
    """Секции договора: [(заголовок, [абзацы]), ...] без шапки и подписей."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    # пропускаем собственную шапку договора (до «1. ОБЩИЕ ПОЛОЖЕНИЯ»)
    start = next(i for i, l in enumerate(lines) if re.match(r"^1\.\s", l))
    end = next(i for i, l in enumerate(lines) if l.startswith("ПОДПИСИ СТОРОН"))
    sections, current = [], None
    for line in lines[start:end]:
        m = re.match(r"^(\d+)\.\s+(.+)$", line)
        if m:
            current = (f"{m.group(1)}. {m.group(2)}", [])
            sections.append(current)
        else:
            if current is not None:
                current[1].append(line)
    return sections


def build():
    register_fonts()

    body = ParagraphStyle("body", fontName="Arial", fontSize=9.2, leading=13.5, textColor=DARK)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=14)
    h_section = ParagraphStyle("h_section", fontName="Arial-Bold", fontSize=10.5, leading=15,
                               textColor=GREEN, spaceBefore=11, spaceAfter=5)
    th = ParagraphStyle("th", fontName="Arial-Bold", fontSize=9, textColor=DARK)
    td = ParagraphStyle("td", fontName="Arial", fontSize=9, textColor=DARK)
    small = ParagraphStyle("small", fontName="Arial", fontSize=7.5, leading=10, textColor=MUTED)

    doc = SimpleDocTemplate(
        str(TARGET), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
        title="Страховой полис КАСКО № MR-2026-000456",
        author="ООО «СК «Меридиан»",
    )

    story = []

    # --- Шапка бланка ---
    brand = Table(
        [[Paragraph("СК «МЕРИДИАН»", ParagraphStyle("brand", fontName="Arial-Bold", fontSize=15, textColor=colors.white)),
          Paragraph("СТРАХОВОЙ ПОЛИС КАСКО<br/>программа «ЭКОНОМ»",
                    ParagraphStyle("poltype", fontName="Arial-Bold", fontSize=12, leading=16,
                                   textColor=colors.white, alignment=2))]],
        colWidths=[doc.width / 2 - 6, doc.width / 2 - 6],
    )
    brand.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GREEN),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (0, 0), 14),
        ("RIGHTPADDING", (-1, 0), (-1, 0), 14),
    ]))
    story.append(brand)
    story.append(Spacer(1, 6))

    story.append(Paragraph(
        "Серия МР-2026 · № MR-2026-000456 · Договор страхования средств автотранспорта от 09.12.2026",
        ParagraphStyle("sub", fontName="Arial", fontSize=9, textColor=MUTED)))
    story.append(Spacer(1, 10))

    # --- Таблица реквизитов ---
    rows = [
        ("Страховщик", "ООО «Страховая компания «Меридиан», лицензии СИ № 4523-Д, СЛ № 4524-Д"),
        ("Страхователь", "Смирнов Пётр Андреевич"),
        ("Застрахованное ТС", "Toyota Camry, 2022 г. в., VIN XW7**********0456, двигатель № 2AR0413"),
        ("Государственный знак", "А 777 АА 77"),
        ("ПТС", "77АА123456, выдан 12.03.2022"),
        ("Период страхования", "с 00:00 10.12.2026 по 23:59 09.12.2027 (12 месяцев)"),
        ("Страховая сумма", "900 000 (девятьсот тысяч) рублей"),
        ("Безусловная франшиза", "20 000 рублей по каждому страховому случаю"),
        ("Страховая премия", "48 500 (сорок восемь тысяч пятьсот) рублей"),
        ("Территория страхования", "Российская Федерация"),
    ]
    data = [[Paragraph(k, th), Paragraph(v, td)] for k, v in rows]
    req = Table(data, colWidths=[52 * mm, doc.width - 52 * mm])
    req.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F3F8F3")]),
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(req)
    story.append(Spacer(1, 14))

    story.append(Paragraph("УСЛОВИЯ ДОГОВОРА", h_section))

    # --- Текст договора ---
    for title, paragraphs in parse_source(SOURCE.read_text(encoding="utf-8")):
        story.append(Paragraph(title, h_section))
        for p in paragraphs:
            style = bullet if re.match(r"^[а-е]\.", p) else body
            story.append(Paragraph(p, style))

    # --- Подписи ---
    story.append(Spacer(1, 18))
    sign = Table(
        [[Paragraph("СТРАХОВЩИК<br/><br/>ООО «СК «МЕРИДИАН»<br/><br/>________________ / Ковалёв Д.С. /<br/>М.П.", td),
          Paragraph("СТРАХОВАТЕЛЬ<br/><br/><br/><br/>________________ / Смирнов П.А. /", td)]],
        colWidths=[doc.width / 2 - 6, doc.width / 2 - 6],
    )
    sign.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(sign)

    story.append(Spacer(1, 12))
    story.append(Paragraph(
        "ООО «СК «Меридиан» · 115114, г. Москва, ул. Летниковская, д. 10 · 8 800 555-04-56 · meridian-ins.ru<br/>"
        "Настоящий документ оформлен на бланке серии МР-2026. Информация не является публичной офертой.",
        small))

    doc.build(story)
    print(f"OK: {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    build()

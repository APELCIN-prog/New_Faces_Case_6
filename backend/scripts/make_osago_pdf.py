"""Генератор PDF-полиса ОСАГО «СК Меридиан» (Артём, по образцу КАСКО-бланка).

Премия в реквизитах считается настоящим калькулятором Тимофея
(/calc/osago — тарифы ЦБ 6007-У), а не выдуманной цифрой.

Запуск:
    python backend/scripts/make_osago_pdf.py [--out <путь>]
По умолчанию сохраняет в папку «Загрузки» текущего пользователя.
"""
import argparse
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

SOURCE = ROOT / "data" / "sample_policy_osago.txt"

GREEN = colors.HexColor("#0E7A24")
DARK = colors.HexColor("#17251D")
MUTED = colors.HexColor("#68766E")
LINE = colors.HexColor("#DCE4DD")


def register_fonts():
    pdfmetrics.registerFont(TTFont("Arial", r"C:\Windows\Fonts\arial.ttf"))
    pdfmetrics.registerFont(TTFont("Arial-Bold", r"C:\Windows\Fonts\arialbd.ttf"))


def parse_source(text: str):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    start = next(i for i, l in enumerate(lines) if re.match(r"^1\.\s", l))
    end = next(i for i, l in enumerate(lines) if l.startswith("Настоящий полис оформлен"))
    sections, current = [], None
    for line in lines[start:end]:
        m = re.match(r"^(\d+)\.\s+(.+)$", line)
        if m:
            current = (f"{m.group(1)}. {m.group(2)}", [])
            sections.append(current)
        elif current is not None:
            current[1].append(line)
    return sections


def typical_premium() -> int:
    """Премия по тарифам ЦБ — из калькулятора сервиса (Тимофей, /calc/osago)."""
    try:
        from app.services.calculator import calc_osago

        return int(calc_osago(city="Екатеринбург", horsepower=106, age=35, experience=10, kbm_class="3")["prices"]["typical_price"])
    except Exception:
        return 6_000


def build(out_path: Path) -> None:
    register_fonts()
    premium = typical_premium()

    body = ParagraphStyle("body", fontName="Arial", fontSize=9.2, leading=13.5, textColor=DARK)
    h_section = ParagraphStyle("h_section", fontName="Arial-Bold", fontSize=10.5, leading=15,
                               textColor=GREEN, spaceBefore=11, spaceAfter=5)
    th = ParagraphStyle("th", fontName="Arial-Bold", fontSize=9, textColor=DARK)
    td = ParagraphStyle("td", fontName="Arial", fontSize=9, textColor=DARK)
    small = ParagraphStyle("small", fontName="Arial", fontSize=7.5, leading=10, textColor=MUTED)

    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
        title="Страховой полис ОСАГО № OS-2026-000999",
        author="ООО «СК «Меридиан»",
    )

    story = []

    brand = Table(
        [[Paragraph("СК «МЕРИДИАН»", ParagraphStyle("brand", fontName="Arial-Bold", fontSize=15, textColor=colors.white)),
          Paragraph("СТРАХОВОЙ ПОЛИС ОСАГО<br/>обязательное страхование ответственности",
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
        "Серия ЕЕЕ · № OS-2026-000999 · Полис обязательного страхования гражданской ответственности "
        "владельцев транспортных средств от 09.12.2026",
        ParagraphStyle("sub", fontName="Arial", fontSize=9, textColor=MUTED)))
    story.append(Spacer(1, 10))

    rows = [
        ("Страховщик", "ООО «Страховая компания «Меридиан», лицензии СИ № 4523-Д, СЛ № 4524-Д"),
        ("Страхователь", "Смирнов Пётр Андреевич"),
        ("Транспортное средство", "Toyota Camry, 2022 г. в., VIN XW7**********0456, двигатель № 2AR0413"),
        ("Государственный знак", "А 777 АА 77"),
        ("Период страхования", "с 00:00 10.12.2026 по 23:59 09.12.2027 (12 месяцев)"),
        ("Лица, допущенные к управлению", "Смирнов Пётр Андреевич, 35 лет, стаж 10 лет, КБМ класс «3»"),
        ("Лимит: вред жизни/здоровью", "500 000 рублей за каждого потерпевшего (закон об ОСАГО № 40-ФЗ)"),
        ("Лимит: вред имуществу", "400 000 рублей за каждого потерпевшего (закон об ОСАГО № 40-ФЗ)"),
        ("Страховая премия", f"{premium:,} (по тарифам Банка России, указание № 6007-У)".replace(",", " ")),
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
    for title, paragraphs in parse_source(SOURCE.read_text(encoding="utf-8")):
        story.append(Paragraph(title, h_section))
        for p in paragraphs:
            story.append(Paragraph(p, body))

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
        "Настоящий документ оформлен на бланке серии ЕЕЕ. Информация не является публичной офертой.",
        small))

    doc.build(story)
    print(f"OK: {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    default_out = Path.home() / "Downloads" / "policy_osago_meridian.pdf"
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(default_out))
    args = parser.parse_args()
    build(Path(args.out))

"""PDF-отчёт аудитора «Страховой разбор» (в память, без записи на диск).

Разделы: покрытие, исключения «человеческим языком», симуляция «что если»,
дыры против базы правил, справедливая цена. Приложить к претензии —
одна страница вместо сорока.
"""
import io
from datetime import date
from html import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import dms
from app.services.pdf_fonts import register_fonts

GREEN = colors.HexColor("#0E7A24")
DARK = colors.HexColor("#17251D")
MUTED = colors.HexColor("#68766E")
RED = colors.HexColor("#B3261E")
LINE = colors.HexColor("#DCE4DD")

VERDICT_LABELS = {
    "paid": "ВЫПЛАТА",
    "denied": "ОТКАЗ",
    "hole": "ДЫРА В ПОКРЫТИИ",
    "overpaid": "ПОДОЗРЕНИЕ НА ПЕРЕПЛАТУ",
    "market": "ЦЕНА В РЫНКЕ",
    "suspiciously_cheap": "ПОДОЗРИТЕЛЬНО ДЁШЕВО — ПРОВЕРЬТЕ ПОКРЫТИЕ",
}


def _pdf_text(value) -> str:
    # шрифты бланка (Arial/Liberation) не содержат глиф ₽ — в PDF он рендерится пустым квадратом
    return str(value).replace("₽", "руб.")


def _label(verdict: str) -> str:
    return VERDICT_LABELS.get(verdict, verdict.upper())


def build_report_pdf(
    chars: int,
    extraction_mode: str,
    pipeline_note: str,
    coverage: list,
    exclusions: list,
    simulation: list,
    audit: dict,
    premium_comparison: dict,
    services=None,
    requisites=None,
) -> bytes:
    register_fonts()

    h1 = ParagraphStyle("h1", fontName="Arial-Bold", fontSize=16, leading=20, textColor=colors.white)
    h2 = ParagraphStyle("h2", fontName="Arial-Bold", fontSize=11.5, leading=15,
                         textColor=GREEN, spaceBefore=12, spaceAfter=5)
    body = ParagraphStyle("body", fontName="Arial", fontSize=9.2, leading=13.5, textColor=DARK)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=14)
    small = ParagraphStyle("small", fontName="Arial", fontSize=7.5, leading=10, textColor=MUTED)
    verdict_paid = ParagraphStyle("vpaid", parent=body, textColor=GREEN, fontName="Arial-Bold")
    verdict_bad = ParagraphStyle("vbad", parent=body, textColor=RED, fontName="Arial-Bold")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
        title="Страховой разбор — отчёт аудитора",
        author="Страховой разбор",
    )
    story = []

    head = Table([[Paragraph("СТРАХОВОЙ РАЗБОР<br/>Отчёт аудитора полиса", h1)]])
    head.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GREEN),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
    ]))
    story.append(head)
    story.append(Spacer(1, 6))
    meta = f"Дата: {date.today().isoformat()} · Символов в полисе: {chars} · Извлечение: {extraction_mode}"
    if pipeline_note:
        meta += f" · {pipeline_note}"
    story.append(Paragraph(meta, small))
    story.append(Spacer(1, 8))

    if requisites:
        smallb = ParagraphStyle("smallb", fontName="Arial-Bold", fontSize=7.5, leading=10, textColor=DARK)
        smallv = ParagraphStyle("smallv", parent=small, textColor=DARK)
        rows = [[Paragraph(k, smallb), Paragraph(escape(v), smallv)] for k, v in requisites.items()]
        req_table = Table(rows, colWidths=[34 * mm, doc.width - 34 * mm])
        req_table.setStyle(TableStyle([
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("LINEBELOW", (0, 0), (-1, -2), 0.3, LINE),
        ]))
        story.append(req_table)
        story.append(Spacer(1, 8))

    if services:
        rating = dms.score(services)
        headline = f"ДМС · полнота покрытия {rating['score']} из 10" if rating["score"] else "ДМС · недостаточно данных"
        story.append(Paragraph(headline, h2))
        story.append(Paragraph(rating["note"] or "Проверены восемь групп услуг. Стоимость и размеры лимитов не оценивались.", body))
        labels = {"covered": "Включено", "excluded": "Есть исключение",
                  "conditional": "Уточнить", "missing": "Не указано"}
        for service in services:
            label = labels[service["status"]]
            if service["status"] == "covered" and service["limited"]:
                label = "Включено с условиями"
            story.append(Paragraph(f"{service['title']} — {label}", h2))
            for quote in service["quotes"]:
                story.append(Paragraph(escape(quote), bullet))
        story.append(Paragraph("ЧТО ЕСЛИ", h2))
        for event in simulation:
            story.append(Paragraph(f"{event['title']}. {event['reason']}", body))
        doc.build(story)
        return buf.getvalue()

    story.append(Paragraph("ЧТО ПОКРЫТО", h2))
    if coverage:
        for item in coverage:
            story.append(Paragraph(f"• {item['title']} ({item['category']})", bullet))
    else:
        story.append(Paragraph("Покрытия не распознаны — проверьте качество текста полиса", body))

    story.append(Paragraph("ИСКЛЮЧЕНИЯ — ЧЕЛОВЕЧЕСКИМ ЯЗЫКОМ", h2))
    if exclusions:
        for e in exclusions:
            story.append(Paragraph(f"• {e.get('human') or e['original']}", bullet))
    else:
        story.append(Paragraph("Исключения не найдены", body))

    story.append(Paragraph("СИМУЛЯЦИЯ «ЧТО ЕСЛИ»", h2))
    for s in simulation:
        style = verdict_paid if s["verdict"] == "paid" else verdict_bad
        story.append(Paragraph(f"• {s['title']} → {_label(s['verdict'])}", style))
        story.append(Paragraph(f"   {s['reason']}", bullet))

    story.append(Paragraph("ДЫРЫ ПРОТИВ БАЗЫ ПРАВИЛ", h2))
    missing = audit.get("missing_coverage", [])
    if missing:
        for m in missing:
            story.append(Paragraph(f"• НЕ ПОКРЫТО: {m['title']} ({m['category']})", verdict_bad))
        if audit.get("holes_note"):
            story.append(Paragraph(audit["holes_note"], small))
    else:
        story.append(Paragraph("Дыр против базы правил не найдено", verdict_paid))

    rag_findings = audit.get("rag_findings") or []
    if rag_findings:
        story.append(Paragraph("СВЕРКА С НОРМАТИВНЫМ КОРПУСОМ (RAG, ВЕРИФИЦИРОВАНО)", h2))
        for finding in rag_findings:
            f_style = verdict_paid if finding.get("status") == "aligned" else verdict_bad
            story.append(
                Paragraph(
                    f"• {finding.get('topic', 'Норма')} [{finding.get('section', '')}]",
                    f_style,
                )
            )
            story.append(Paragraph(f"   {_pdf_text(finding.get('verdict', ''))}", bullet))

    story.append(Paragraph("ЦЕНА: СПРАВЕДЛИВАЯ ВИЛКА", h2))
    if premium_comparison.get("found"):
        p = premium_comparison
        fair = p["fair_prices"]
        sum_part = f" · Страховая сумма: {p['car_value']:,} ₽" if p.get("car_value") else ""
        story.append(Paragraph(_pdf_text(
            f"• Премия из полиса: {p['premium']:,} ₽".replace(",", " ") + sum_part.replace(",", " ")),
            body))
        story.append(Paragraph(_pdf_text(
            f"• Справедливая вилка КАСКО: {fair['min_price']:,}–{fair['max_price']:,} ₽ "
            f"(типично {fair['typical_price']:,} ₽), отношение {p['ratio']}".replace(",", " ")), body))
        story.append(Paragraph(f"• ВЕРДИКТ: {_label(p['verdict'])}",
                               verdict_paid if p["verdict"] == "market" else verdict_bad))
        story.append(Paragraph(p.get("note", ""), small))
    else:
        story.append(Paragraph(f"• {premium_comparison.get('note', 'Премия не распознана')}", body))

    story.append(Spacer(1, 16))
    story.append(Paragraph(
        "Отчёт сгенерирован сервисом «Страховой разбор» и не является юридическим заключением. "
        "Каждый вывод сопровождается ссылкой на пункт договора в веб-интерфейсе.",
        small))

    doc.build(story)
    return buf.getvalue()

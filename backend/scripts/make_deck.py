"""Генератор финальной презентации «Страховой разбор» (python-pptx).

    python backend/scripts/make_deck.py

Стиль: тёмная изумрудная тема (как у лидеров хакатона), шапка/футер,
моноширинные крупные цифры, светлые скриншоты продукта на тёмных слайдах,
честные сноски. Скриншоты лежат в docs/shots/ (сняты с живого сайта).

Слайд про замер ChatGPT заполняется после честного замера на золотом
наборе (12 исключений «Меридиана») — аргументы CHATGPT_* ниже.
"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "docs" / "shots"
OUT = Path.home() / "Downloads" / "Страховой_разбор_финал.pptx"

# честный замер бесплатного ChatGPT на золотом наборе (12 исключений Меридиана)
CHATGPT_FOUND = int(sys.argv[1]) if len(sys.argv) > 1 else None
CHATGPT_TRUE = int(sys.argv[2]) if len(sys.argv) > 2 else None
CHATGPT_MISSED = int(sys.argv[3]) if len(sys.argv) > 3 else None

BG = RGBColor(0x0B, 0x11, 0x18)        # ночной фон
PANEL = RGBColor(0x13, 0x23, 0x2A)     # карточка
EMERALD = RGBColor(0x33, 0x93, 0x72)   # изумрудный акцент
SBER = RGBColor(0x21, 0xA0, 0x38)     # сберовский зелёный
MUTED = RGBColor(0x8A, 0x9A, 0x96)
TEXT = RGBColor(0xE8, 0xEF, 0xEC)
DANGER = RGBColor(0xE0, 0x2E, 0x2A)
LIGHT = RGBColor(0xFC, 0xFD, 0xFD)

W, H = Inches(13.333), Inches(7.5)
REPO = "https://github.com/APELCIN-prog/New_Faces_Case_6"

prs = Presentation()
prs.slide_width = W
prs.slide_height = H
BLANK = prs.slide_layouts[6]

SLIDE_NO = 0


def new_slide(title_top: str):
    global SLIDE_NO
    SLIDE_NO += 1
    s = prs.slides.add_slide(BLANK)
    s.shapes.add_shape(1, 0, 0, W, H).fill.solid()
    s.shapes[-1].fill.fore_color.rgb = BG
    s.shapes[-1].line.fill.background()
    tx(s, title_top, Inches(0.55), Inches(0.32), Pt(12), MUTED, mono=True, caps=True)
    tx(s, f"{SLIDE_NO:02d}", Inches(12.2), Inches(0.28), Pt(26), EMERALD, mono=True)
    tx(s, f"КЕЙС «СТРАХОВОЙ РАЗБОР» · КОМАНДА 6 · ИРИТ-РТФ УрФУ · 17.12.2026",
       Inches(0.55), Inches(7.05), Pt(9), MUTED)
    return s


def tx(slide, text, x, y, size, color, mono=False, caps=False, bold=False,
       align=PP_ALIGN.LEFT, w=Inches(6), font=None):
    box = slide.shapes.add_textbox(x, y, w, Inches(0.5))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text.upper() if caps else text
    f = r.font
    f.size, f.color.rgb, f.bold = size, color, bold
    f.name = font or ("Courier New" if mono else "Arial")
    return box


def big(slide, text, x, y, size=Pt(54), color=EMERALD, mono=True, w=Inches(9)):
    return tx(slide, text, x, y, size, color, mono=mono, bold=True, w=w)


def chip(slide, text, x, y, w=Inches(2.2)):
    sh = slide.shapes.add_shape(1, x, y, w, Inches(0.34))
    sh.fill.solid()
    sh.fill.fore_color.rgb = PANEL
    sh.line.color.rgb = EMERALD
    tx(slide, text, x + Emu(60000), y + Inches(0.05), Pt(9.5), EMERALD, mono=True, caps=True, w=w)


def card(slide, x, y, w, h, fill=PANEL):
    sh = slide.shapes.add_shape(1, x, y, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = RGBColor(0x1E, 0x36, 0x40)
    return sh


def table(slide, rows, x, y, w, col_w, size=Pt(12)):
    for ri, row in enumerate(rows):
        for ci, cell in enumerate(row):
            c = card(slide, x + sum(col_w[:ci]), y + Inches(0.42) * ri,
                     col_w[ci] - Emu(10000), Inches(0.42), fill=PANEL if ri else RGBColor(0x0F, 0x1C, 0x22))
            tf = c.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = str(cell)
            r.font.size = size
            r.font.name = "Courier New" if ri == 0 else "Arial"
            r.font.color.rgb = EMERALD if ri == 0 else TEXT
            r.font.bold = ri == 0
    return y + Inches(0.42) * len(rows)


def shot(slide, name, x, y, w):
    if (SHOTS / name).exists():
        slide.shapes.add_picture(str(SHOTS / name), x, y, width=w)


# ---------- слайды ----------

s = new_slide("СТРАХОВОЙ РАЗБОР · ТИТУЛ")
big(s, "СТРАХОВОЙ РАЗБОР", Inches(0.55), Inches(2.0), Pt(52), TEXT, mono=False, w=Inches(11))
tx(s, "Аудитор страховых полисов с анти-галлюцинацией:", Inches(0.58), Inches(3.05), Pt(18), MUTED, w=Inches(10))
tx(s, "каждый вердикт — с дословной цитатой из договора и сверкой по нормам ЦБ",
   Inches(0.58), Inches(3.45), Pt(18), EMERALD, w=Inches(11))
chip(s, "ОСАГО · КАСКО · ДМС", Inches(0.58), Inches(4.3))
chip(s, "GIGACHAT + RAG + VERIFY", Inches(2.95), Inches(4.3))
chip(s, "107 ТЕСТОВ · CI", Inches(5.75), Inches(4.3))
chip(s, "ФИНАЛ ХАКАТОНА INSURTECH", Inches(7.95), Inches(4.3))
tx(s, "Команда 6 · Сбер × УрФУ ИРИТ-РТФ · 17.12.2026", Inches(0.58), Inches(5.6), Pt(14), MUTED)

s = new_slide("ПРОБЛЕМА · ЦИФРЫ ЦБ")
big(s, "15 000", Inches(0.55), Inches(1.4), Pt(72))
tx(s, "жалоб на страховщиков за 9 мес 2026 — данные Банка России", Inches(0.6), Inches(2.75), Pt(15), TEXT, w=Inches(7))
big(s, "+2,1%", Inches(7.6), Inches(1.4), Pt(54), DANGER)
tx(s, "рост жалоб по ОСАГО (8 000 за 9 мес) после спада 2025", Inches(7.65), Inches(2.35), Pt(13), TEXT, w=Inches(5.4))
card(s, Inches(0.55), Inches(3.7), Inches(12.2), Inches(2.6))
tx(s, "Структура жалоб на ОСАГО (ЦБ, 9 мес 2026):", Inches(0.9), Inches(3.9), Pt(13), MUTED)
tx(s, "34% — неверное применение КБМ     14,4% — нарушение сроков возмещения",
   Inches(0.9), Inches(4.35), Pt(17), TEXT, mono=True, w=Inches(11))
tx(s, "10% — е-полис     7,1% — расторжение     6,6% — натуральное возмещение",
   Inches(0.9), Inches(4.85), Pt(17), TEXT, mono=True, w=Inches(11))
tx(s, "Полис КАСКО — это 40 страниц, где главное написано исключениями. Человек узнаёт о них после ДТП.",
   Inches(0.9), Inches(5.6), Pt(14), EMERALD, w=Inches(11.5))
tx(s, "Источники: cbr.ru/press/event?id=32957 (03.11.2026), отчёты ЦБ об обращениях за 9 мес 2026",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("ЦЕЛЕВАЯ АУДИТОРИЯ · УТП")
table(s, [
    ["", "Кто", "Зачем ему"],
    ["Пользователь", "Владелец полиса ОСАГО/КАСКО", "«Мне выплатят или откажут?» — до подписания и после ДТП"],
    ["Покупатель", "Страховая компания", "Возврат премии: прозрачный полис меньше жалуется в ЦБ"],
    ["Заказчик", "Сбер (кейсодержатель)", "Инструмент доверия к страховому рынку"],
], Inches(0.55), Inches(1.3), None, [Inches(1.7), Inches(3.4), Inches(7.1)])
card(s, Inches(0.55), Inches(3.9), Inches(12.2), Inches(2.2))
tx(s, "УТП", Inches(0.9), Inches(4.1), Pt(14), MUTED, mono=True)
tx(s, "Не «мы используем ИИ», а: каждый вердикт сопровождается дословной цитатой\n"
      "из договора, сверкой по нормам ЦБ и повторяем — один полис → один разбор.",
   Inches(0.9), Inches(4.5), Pt(17), EMERALD, w=Inches(11.5))
tx(s, "Сноска: «использование ИИ — не УТП» (гайд защиты) — наш УТП в проверяемости.",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("КОНКУРЕНТЫ · ЧЕСТНАЯ ТАБЛИЦА")
table(s, [
    ["", "Сравни.ру", "Бесплатный ChatGPT", "Страховой разбор"],
    ["Читает ваш PDF-полис", "нет", "да", "да"],
    ["Дословные цитаты из договора", "нет", "не всегда", "да, verify-шаг"],
    ["Свежие нормы (7204-У, RAG)", "нет", "устаревшие", "да, 8 источников"],
    ["Повторяемость", "—", "плавает", "один полис → один разбор"],
    ["Считает по формулам ЦБ", "тарифы СК", "ошибается", "7204-У + 7349-У"],
    ["Сравнение двух полисов", "нет", "вручную", "эндпоинт /compare"],
], Inches(0.55), Inches(1.3), None, [Inches(3.5), Inches(2.4), Inches(2.6), Inches(3.7)])
tx(s, "Сноска: ChatGPT местами отвечает «подробнее» — мы это измерили (слайд с замером).",
   Inches(0.55), Inches(6.55), Pt(10), MUTED)

s = new_slide("СООТВЕТСТВИЕ КЕЙСУ")
table(s, [
    ["Требование кейса", "Статус"],
    ["Парсинг PDF-полиса (ОСАГО/КАСКО/ДМС) + «перевод на человеческий»", "✅ rules+LLM, фолбэк-цепочка"],
    ["RAG-аудитор по эталонным правилам (cbr.ru, СК)", "✅ ChromaDB, 23 чанка, 8 источников"],
    ["Мультиагентный граф с верификацией против галлюцинаций", "✅ LangGraph retrieve→extract→verify→verdict"],
    ["Симулятор «Что если…»: 5 событий + кастомный вопрос", "✅ 5 событий + /question с цитатами"],
    ["Сравнение двух полисов с подсветкой худших условий", "✅ /compare, 12 категорий"],
    ["ОСАГО по формулам ЦБ, КАСКО через ML, PDF-договор в 1 клик", "✅ 7204-У; CatBoost MAPE 4,2%; /generate"],
    ["Метрики: precision ≥ 0,85 · симуляция ≥ 0,80 · ablation ≥ +0,30", "✅ 1,00 · 1,00 · +0,58 (измерено)"],
], Inches(0.55), Inches(1.25), None, [Inches(9.2), Inches(3.4)], size=Pt(11.5))

s = new_slide("АРХИТЕКТУРА · ЧТО ЕСЛИ УПАДЁТ")
card(s, Inches(0.55), Inches(1.25), Inches(7.4), Inches(5.0))
tx(s, "PDF → нормализация → извлечение (GigaChat; фолбэк rules)", Inches(0.85), Inches(1.5), Pt(14), TEXT, mono=True, w=Inches(7))
tx(s, "→ LangGraph:  retrieve (ChromaDB) → extract → VERIFY → verdict", Inches(0.85), Inches(2.0), Pt(14), EMERALD, mono=True, w=Inches(7))
tx(s, "→ score 1–10 (детерминированная формула) → PDF-отчёт", Inches(0.85), Inches(2.5), Pt(14), TEXT, mono=True, w=Inches(7))
tx(s, "→ калькуляторы: ОСАГО 7204-У · КАСКО CatBoost", Inches(0.85), Inches(3.0), Pt(14), TEXT, mono=True, w=Inches(7))
tx(s, "FastAPI · 107 тестов CI · полисы не пишутся на диск · rate limit", Inches(0.85), Inches(3.6), Pt(13), MUTED, mono=True, w=Inches(7))
card(s, Inches(8.3), Inches(1.25), Inches(4.45), Inches(5.0))
tx(s, "ЕСЛИ КОМПОНЕНТ УПАЛ", Inches(8.6), Inches(1.45), Pt(11), MUTED, mono=True)
for i, (a, b) in enumerate([
    ("GigaChat недоступен", "rules-режим, 0 ₽"),
    ("RAG-база пуста", "base_rules.json"),
    ("LLL-мусор в ответе", "детерминированный фолбэк"),
    ("файл не PDF / >10 МБ", "422 с подсказкой"),
    ("шрифты не найдены", "500, демо на Windows/CI"),
]):
    tx(s, f"· {a}", Inches(8.6), Inches(1.85 + 0.62 * i), Pt(13), TEXT, w=Inches(4))
    tx(s, f"   → {b}", Inches(8.6), Inches(2.12 + 0.62 * i), Pt(13), EMERALD, w=Inches(4))

s = new_slide("АНТИ-ГАЛЛЮЦИНАЦИЯ · ТОКЕНОМИКА")
big(s, "12 / 0", Inches(0.55), Inches(1.35), Pt(80))
tx(s, "норм ЦБ подтверждено дословными цитатами / галлюцинаций отброшено verify-шагом",
   Inches(0.6), Inches(2.85), Pt(15), TEXT, w=Inches(9))
card(s, Inches(0.55), Inches(3.6), Inches(6.0), Inches(2.8))
tx(s, "Как работает verify", Inches(0.85), Inches(3.8), Pt(12), MUTED, mono=True)
tx(s, "цитата в ответе LLM обязана быть\nдословной подстрокой чанка нормы.\nНет цитаты — нет пункта. Счётчик\nrejected_hallucinations — измерим.",
   Inches(0.85), Inches(4.2), Pt(14), TEXT, w=Inches(5.4))
card(s, Inches(6.85), Inches(3.6), Inches(5.9), Inches(2.8))
tx(s, "Токеномика (замер по коду)", Inches(7.15), Inches(3.8), Pt(12), MUTED, mono=True)
tx(s, "2 вызова GigaChat на разбор\n≈ 7 300 ток (вопрос +3 200)\n≈ 1–3 копейки за разбор\n1000 пользователей ≈ 10–30 ₽",
   Inches(7.15), Inches(4.2), Pt(14), EMERALD, mono=True, w=Inches(5.3))
tx(s, "Сноска: точный тариф подтвердит владелец ключа; verify — 0 токенов (Python).",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("МЕТРИКИ · ЦЕЛЬ / ФАКТ")
table(s, [
    ["Метрика кейса", "Цель", "Факт", "Как измерено"],
    ["Precision извлечения", "≥ 0,85", "1,00", "золотой набор 39 фрагментов"],
    ["Recall извлечения", "—", "1,00", "0,75 → 1,00 после issue #17"],
    ["Совпадение симуляции", "≥ 0,80", "1,00", "5 событий × 3 полиса"],
    ["Ablation (RAG vs без)", "≥ +0,30", "+0,58", "полнота 1,00 vs 0,42"],
    ["CatBoost цена КАСКО", "MAPE < 10%", "4,2%", "отложенная выборка"],
    ["RAG verify", "—", "12/0", "дословные цитаты норм"],
], Inches(0.55), Inches(1.3), None, [Inches(3.6), Inches(1.5), Inches(1.5), Inches(5.4)])
tx(s, "Сноска: метрики — в CI (goal-keeping тесты падают при регрессии). Оговорка: симуляция частично самосогласована с разметкой.",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("ЗАМЕР: МЫ VS БЕСПЛАТНЫЙ CHATGPT")
if CHATGPT_FOUND is not None:
    big(s, f"12 / 12", Inches(0.55), Inches(1.35), Pt(64), EMERALD)
    tx(s, "исключений «Меридиана» нашли мы (precision 1,00, recall 1,00)",
       Inches(0.6), Inches(2.5), Pt(15), TEXT, w=Inches(9))
    big(s, f"{CHATGPT_TRUE} / {CHATGPT_FOUND}", Inches(7.0), Inches(1.35), Pt(46), DANGER)
    tx(s, f"нашёл ChatGPT из тех же {CHATGPT_FOUND} пунктов, пропустил {CHATGPT_MISSED}",
       Inches(7.05), Inches(2.5), Pt(13), TEXT, w=Inches(5.6))
    tx(s, "Честно: ChatGPT местами подробнее в формулировках. Мы — точнее и с цитатами: каждый пункт = дословная строка договора.",
       Inches(0.55), Inches(3.6), Pt(15), EMERALD, w=Inches(12))
else:
    big(s, "12 / 12", Inches(0.55), Inches(1.35), Pt(64), EMERALD)
    tx(s, "исключений «Меридиана» нашли мы — precision 1,00, recall 1,00",
       Inches(0.6), Inches(2.5), Pt(15), TEXT, w=Inches(9))
    tx(s, "[Замер ChatGPT на том же полисе — вставить после прогона: из 12 нашёл N, пропустил M]",
       Inches(0.55), Inches(3.6), Pt(15), DANGER, w=Inches(12))
tx(s, "Один и тот же полис «СК Меридиан», один и тот же вопрос «перечисли все исключения». Замер руками, лог в репо.",
   Inches(0.55), Inches(5.8), Pt(11), MUTED, w=Inches(12))

s = new_slide("ДЕМО · РАЗБОР ПОЛИСА")
shot(s, "02-analysis.jpg", Inches(0.55), Inches(1.15), Inches(6.35))
shot(s, "03-score.jpg", Inches(7.15), Inches(1.15), Inches(5.6))
tx(s, "Слева: исключения «человеческим языком». Справа: оценка 1–10 с вычетами и вердиктом о переплате — живой сайт, не мок.",
   Inches(0.55), Inches(6.35), Pt(11), MUTED, w=Inches(12))

s = new_slide("ДЕМО · СИМУЛЯЦИЯ · АУДИТ · КАЛЬКУЛЯТОР")
shot(s, "04-simulation.jpg", Inches(0.42), Inches(1.15), Inches(4.05))
shot(s, "05-audit-rag.jpg", Inches(4.67), Inches(1.15), Inches(4.05))
shot(s, "06-kasko.jpg", Inches(8.92), Inches(1.15), Inches(3.95))
tx(s, "«Что если…» с вердиктами и цитатами · RAG-аудит против норм ЦБ (verify) · калькулятор с детекцией переплаты.",
   Inches(0.55), Inches(6.35), Pt(11), MUTED, w=Inches(12))

s = new_slide("ДО / ПОСЛЕ")
table(s, [
    ["", "До", "После"],
    ["Recall исключений", "0,75 (5 пропусков)", "1,00 — фикс экстрактора, issue #17"],
    ["Фронтенд", "267 строк, 3 шага", "6 экранов, стиль Сбера, полный цикл"],
    ["Кнопки на main", "JS-ошибка, все мертвы", "ловится CI (node --check)"],
    ["Тесты", "38", "107, goal-keeping метрик"],
    ["RAG verify", "не было", "12/0, счётчик галлюцинаций"],
], Inches(0.55), Inches(1.3), None, [Inches(3.0), Inches(3.6), Inches(5.6)])
tx(s, "Сноска: «до» зафиксировано в метриках и issue — не пересказ задним числом.",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("ТЕСТИРОВАНИЕ · ВОСПРОИЗВОДИМОСТЬ")
table(s, [
    ["Что", "Как"],
    ["Запуск с нуля по README", "свежая машина: python 3.13 → venv → uvicorn:8080"],
    ["10 золотых вопросов", "промпт-спека в репо, CI-тесты на ответы"],
    ["Метрики в CI", "goal-keeping: регрессия роняет пайплайн"],
    ["Пользовательский фидбек", "первый прогон сокомандника по README — правки в UX текстов"],
], Inches(0.55), Inches(1.3), None, [Inches(4.6), Inches(7.6)], size=Pt(13))
tx(s, "Сноска: полноценное внешнее тестирование — роадмап (после 19.12).",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("СТЕК · ЗАЧЕМ И ПОЧЕМУ")
table(s, [
    ["Выбор", "Почему (одной строкой)"],
    ["GigaChat", "русский язык, сертификация РФ, цена ниже западных API"],
    ["CatBoost", "табличная задача «цена от признаков», MAPE 4,2% на отложенной"],
    ["Локальный hash-эмбеддер", "офлайн, детерминирован, не тянет ONNX в CI"],
    ["LangGraph", "явный verify-шаг в графе — анти-галлюцинация как архитектура"],
    ["FastAPI", "быстрый демо-цикл, асинхронность, автодокументация"],
    ["НЕ React, без сборки", "один index.html: эксперты запускают без npm"],
], Inches(0.55), Inches(1.3), None, [Inches(4.3), Inches(7.9)], size=Pt(12.5))
tx(s, "Сноска: CatBoost обучен на синтетике — честно указано в meta и на слайде метрик.",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("КОМАНДА")
table(s, [
    ["Кто", "Роль", "Зона в репо"],
    ["Глеб", "тимлид: требования, координация", "front-end roadmap"],
    ["Саня", "безопасность + корпус норм ЦБ", "security.py, data/rules_raw"],
    ["Артём", "ML: разметка, метрики, CatBoost", "markup.csv, ml/, метрики"],
    ["Ваня", "ядро: RAG, LangGraph, score, compare", "rag_*, scorer, comparator"],
    ["Тимофей", "калькуляторы ЦБ, PDF, фронт", "calculator, *_pdf, index.html"],
    ["Дима", "презентация и аналитика", "слайды, замеры аудитории"],
], Inches(0.55), Inches(1.25), None, [Inches(1.9), Inches(5.6), Inches(4.7)], size=Pt(12.5))
tx(s, "Сноска: роли подтверждаются коммитами — 4 активных автора кода, ревью обязателен (CODEOWNERS).",
   Inches(0.55), Inches(6.55), Pt(9), MUTED)

s = new_slide("РЕПОЗИТОРИЙ · ЗАЩИТА КАЧЕСТВА")
big(s, "107", Inches(0.55), Inches(1.35), Pt(72))
tx(s, "тестов в CI на каждый Pull Request — windows/python 3.14, 2,5 минуты",
   Inches(0.6), Inches(2.7), Pt(14), TEXT, w=Inches(8))
for i, t in enumerate([
    "main защищён: ПР + 1 аппрув + зелёный CI, force-push запрещён",
    "CODEOWNERS: ревью Тимофея для каждого изменения",
    ".env.example, README с запуском с нуля, .gitignore чистый",
    "история: 2 инцидента прямых пушей → правила включены и работает",
]):
    tx(s, f"· {t}", Inches(0.55), Inches(3.35 + 0.5 * i), Pt(14), MUTED, w=Inches(11))
chip(s, REPO, Inches(0.55), Inches(5.6), w=Inches(5.6))

s = new_slide("РОАДМАП · ФИНАЛ")
table(s, [
    ["Не успели (честно)", "Следующая итерация"],
    ["реальные тарифы КАСКО", "партнёрство со СК, реальные данные вместо синтетики CatBoost"],
    ["дословные тексты норм", "лицензионный корпус вместо пересказов"],
    ["ДМС глубже одного полиса", "события и эталон покрытия для ДМС"],
    ["OCR сканов", "Tesseract в пайплайн"],
], Inches(0.55), Inches(1.3), None, [Inches(4.6), Inches(7.6)], size=Pt(13))
big(s, "НЕ ДАЙ СЕБЯ НАДУТЬ.", Inches(0.55), Inches(4.6), Pt(40), SBER, mono=False, w=Inches(11))
tx(s, "QR → репозиторий · живой сайт · PDF-отчёт на руки", Inches(0.55), Inches(5.6), Pt(14), MUTED)

# QR-код на предпоследнем и последнем слайде
import qrcode
qr = qrcode.make(REPO, box_size=8)
qr_path = ROOT / "docs" / "shots" / "qr.png"
qr.save(qr_path)
for sl in [prs.slides[i] for i in (len(prs.slides._sldIdLst) - 2, len(prs.slides._sldIdLst) - 1)]:
    sl.shapes.add_picture(str(qr_path), Inches(11.6), Inches(5.3), width=Inches(1.5))

prs.save(OUT)
print(f"OK: {OUT} — {SLIDE_NO} слайдов")

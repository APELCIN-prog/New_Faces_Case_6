"""Кастомный свободный вопрос клиента к полису (/api/v1/policy/simulate с полем question).

Использует согласованный с ML-инженером (Артём) system-промпт для GigaChat:
  ответ строго JSON {event, verdict, reason, quote, confidence},
  клэмпинг verdict ∈ {paid, denied, hole},
  обратная проверка дословной цитаты `quote` по тексту полиса (анти-галлюцинация),
  и детерминированный rule-based фолбэк с кодом 200 и полем `note`.
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.extractor import (
    CATEGORY_RULES,
    COVERAGE_MARKERS,
    EXCLUSION_MARKERS,
    extract_coverage,
    extract_exclusions,
    split_sentences,
)
from app.services.gigachat import GigaChatError, gigachat
from app.services.translator import COVERAGE_TITLES

VALID_VERDICTS = {"paid", "denied", "hole"}

# System-промпт согласован с Артёмом (docs/prompt-simulator-question.md)
CUSTOM_QUESTION_SYSTEM_PROMPT = (
    "Ты — помощник по страховому полису (КАСКО или ДМС). Тебе дают текст полиса и вопрос\n"
    "клиента на русском языке.\n\n"
    "Задача:\n"
    "1) Определи, о каком событии спрашивает клиент, и найди в полисе:\n"
    "   - покрыто ли это событие (coverage);\n"
    "   - исключено ли оно (exclusions);\n"
    "   - или полис о нём молчит — тогда это «дыра», исход зависит от страховой.\n"
    "2) Ответь строго валидным JSON без пояснений:\n\n"
    "{\n"
    '  "event": "краткое название события своими словами",\n'
    '  "verdict": "paid | denied | hole",\n'
    '  "reason": "1–2 предложения простым языком: что произойдёт и почему",\n'
    '  "quote": "дословная цитата пункта полиса, на который опираешься",\n'
    '  "confidence": 0.0\n'
    "}\n\n"
    "Правила:\n"
    "- verdict=denied — только если в полисе есть ЯВНОЕ исключение этого события.\n"
    "- verdict=paid — только если есть ЯВНОЕ покрытие.\n"
    "- Явного пункта нет — ставь hole и честно напиши в reason: «полис об этом\n"
    "  молчит, исход зависит от трактовки страховой».\n"
    "- quote — точная цитата из текста полиса, не пересказ. Не нашёл, что\n"
    '  процитировать, — верни пустую строку "".\n'
    "- confidence: 1.0 — пункт найден дословно; 0.6–0.9 — сработала аналогия\n"
    "  (похожий пункт); 0.3–0.5 — это трактовка, а не факт из полиса.\n"
    "- Никаких юридических консультаций и советов «что делать» — только\n"
    "  состояние полиса относительно вопроса."
)

# Приоритетный порядок распознавания намерения в свободном вопросе:
# сначала узкие исключения и специальные элементы (опьянение, гонки, износ, стёкла),
# затем широкие риски (угон, стихия, ДТП/повреждения).
_QUESTION_INTENT_RULES: List[Tuple[str, List[str], List[str]]] = [
    ("alcohol", ["пьян", "выпил", "алкогол", "опьянен", "наркот", "похмель"], ["алкогол", "опьянен", "наркот"]),
    ("offroad", ["гонк", "соревнован", "трек", "дрифт", "бездорож", "заезд"], ["гонк", "соревнован", "трек"]),
    (
        "unofficial_repair",
        ["неофициальн", "гаражн", "самостоятельн ремонт", "сам починил", "без осмотра"],
        ["неофициальн", "без осмотра"],
    ),
    ("terror", ["теракт", "военн", "конфискац", "арест", "беспорядк"], ["теракт", "военн", "конфискац"]),
    (
        "wear",
        ["сцеплени", "коробк", "двигател", "мотор", "тормоз", "подвеск", "износ", "сломал", "поломк"],
        ["износ", "узлов", "агрегатов", "технического обслуживания"],
    ),
    ("commercial", ["такси", "таксовал", "каршеринг"], ["такси", "каршеринг"]),
    (
        "unlisted_driver",
        ["без прав", "не вписан", "не указан в полисе", "передал управление"],
        ["не указанному", "права управления"],
    ),
    (
        "extra_equipment",
        ["дополнительн оборудовани", "тюнинг", "багажник на крыш", "сабвуфер", "нештатн"],
        ["дополнительное оборудование", "не застрахован"],
    ),
    (
        "uts_moral",
        ["моральн вред", "упущенн выгод", "утрат товарн", "утс", "потеря товарной"],
        ["моральный вред", "упущенная выгода", "товарной стоимости"],
    ),
    ("glass", ["стекл", "лобово", "фар", "фонар", "люк", "зеркал"], ["стекл", "фар", "люк", "зеркал"]),
    ("tow", ["эвакуат", "эвакуац", "буксиров"], ["эвакуац", "буксиров"]),
    ("assistance", ["ассистан", "техпомощ", "помощь на дорог"], ["ассистан", "помощь на дорог"]),
    ("theft", ["угнал", "угон", "украл", "похитил", "хищени"], ["угон", "хищени"]),
    (
        "nature",
        ["град", "наводнени", "потоп", "затопил", "ураган", "шторм", "стихи", "пожар", "молния"],
        ["стихийн", "град", "наводнени", "ураган", "пожар"],
    ),
    # --- ОСАГО: ответственность перед третьими лицами (раньше damage: «виноват в дтп») ---
    (
        "third_party_liability",
        [
            "потерпевш", "чужая машин", "чужое авто", "чужой авто", "чуж[оёе] автомобил",
            "вред здоровью", "виновник дтп", "виноват в дтп", "виновник аварии", "ответственност перед",
        ],
        ["ответственност", "потерпевш", "третьих лиц", "вред"],
    ),
    (
        "europe_protocol",
        ["европротокол", "без полиции", "без участия полиции", "извещение"],
        ["европротокол", "без участия полиции", "извещение"],
    ),
    (
        "damage",
        [
            "дтп", "поцарап", "царапин", "вмятин", "врезал", "столкн",
            "удар", "разбил", "бордюр", "столб", "забор", "притер", "парковк", "повредил",
        ],
        ["дтп", "столкновени", "повреждени", "удар"],
    ),
    # --- ДМС: медицинские вопросы (сначала узкие, потом широкая амбулатория) ---
    (
        "preexisting",
        ["хроническ", "уже болел", "болел до", "до покупки полиса", "была болезнь", "врожденн"],
        ["хроническ", "предсуществующ"],
    ),
    (
        "home_visit",
        ["вызов врача", "вызову врача", "врача на дом", "на дом"],
        ["вызов врача", "врача на дом", "на дому"],
    ),
    (
        "inpatient",
        ["стационар", "госпитализац", "операци", "аппендицит", "хирург", "в больнице"],
        ["стационар", "госпитализац", "оперативн", "хирургическ"],
    ),
    (
        "emergency",
        ["скорая помощь", "скорую", "скорая", "неотложн"],
        ["скорая помощь", "скорой помощи", "неотложн"],
    ),
    (
        "diagnostics",
        ["мрт", "кт", "узи", "анализ", "обследован", "диагностик", "рентген"],
        ["лабораторн", "диагностик", "мрт", "узи", "анализ"],
    ),
    (
        "dental",
        ["зуб", "стоматолог", "кариес", "пломб"],
        ["стоматолог", "зубн"],
    ),
    (
        "prophylaxis",
        ["чекап", "прививк", "диспансеризац", "профилактик", "медосмотр"],
        ["чекап", "прививк", "диспансеризац", "профилактик"],
    ),
    (
        "optics",
        ["офтальмолог", "зрени", "очков", "очки"],
        ["офтальмолог", "зрени", "подбор очков"],
    ),
    (
        "outpatient",
        [
            "терапевт", "прием врача", "прием у врача", "поликлиник",
            "консультац", "орви", "грипп", "простуд", "врач",
        ],
        ["амбулатор", "поликлиник", "консультац", "прием врача"],
    ),
]

_QUOTE_NORM = str.maketrans(
    {
        "«": '"',
        "»": '"',
        "„": '"',
        "“": '"',
        "”": '"',
        "—": "-",
        "–": "-",
        "−": "-",
        "ё": "е",
        "Ё": "Е",
    }
)


def _norm_text(value: str) -> str:
    cleaned = (value or "").translate(_QUOTE_NORM).lower()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.strip(' .,;:!?"\'')


def verify_quote_in_policy(quote: str, policy_text: str) -> bool:
    """Обратная проверка цитаты по тексту полиса (анти-галлюцинация)."""
    norm_q = _norm_text(quote)
    if len(norm_q) < 12:
        return False
    return norm_q in _norm_text(policy_text)


def _clamp_verdict(raw_verdict: Any) -> str:
    val = str(raw_verdict or "").strip().lower()
    return val if val in VALID_VERDICTS else "hole"


def _clamp_confidence(raw_conf: Any, default: float = 0.5) -> float:
    try:
        val = float(raw_conf)
    except (TypeError, ValueError):
        return default
    return round(max(0.0, min(1.0, val)), 2)


def _parse_json(raw: str) -> Dict[str, Any]:
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ValueError("GigaChat не вернул JSON для кастомного вопроса")
    return json.loads(match.group(0))


def _is_out_of_scope_question(question_low: str, policy_text: str) -> Optional[str]:
    head_up = (policy_text or "")[:800].upper()
    is_casco_policy = "ОСАГО" not in head_up and "ДМС" not in head_up
    if is_casco_policy and ("осаго" in question_low or "европротокол" in question_low):
        return (
            "Вопрос не относится к этому полису: загружен договор КАСКО (защита своего автомобиля), "
            "а вопрос касается ОСАГО и ответственности перед третьими лицами."
        )
    if is_casco_policy and ("дмс" in question_low or "стоматолог" in question_low or "клиник" in question_low):
        return (
            "Вопрос не относится к этому полису: загружен договор автострахования КАСКО, "
            "а вопрос касается медицинских услуг (ДМС)."
        )
    if "ДМС" in head_up and any(
        kw in question_low
        for kw in ("осаго", "дтп", "врезал", "угнал", "угон", "поцарап", "фар", "стекл", "автомобил", "машин")
    ):
        return (
            "Вопрос не относится к этому полису: загружен договор ДМС (медицинская страховка), "
            "а вопрос касается автомобиля."
        )
    return None


def _find_policy_sentence(
    sentences: List[str],
    markers: List[str],
    keywords: List[str],
    forbid_markers: Optional[List[str]] = None,
) -> str:
    for sent in sentences:
        low = sent.lower().replace("ё", "е")
        if not any(m in low for m in markers):
            continue
        if forbid_markers and any(fm in low for fm in forbid_markers):
            continue
        if any(kw in low for kw in keywords):
            return sent
    return ""


def answer_question_rule_based(
    policy_text: str,
    question: str,
    coverage: Optional[List[Dict]] = None,
    exclusions: Optional[List[Dict]] = None,
    note: str = "",
) -> Dict[str, Any]:
    """Детерминированный ответ на кастомный вопрос по тексту полиса с цитатой."""
    q_clean = question.strip()
    q_low = q_clean.lower().replace("ё", "е")

    out_of_scope_reason = _is_out_of_scope_question(q_low, policy_text)
    if out_of_scope_reason is not None:
        return {
            "event_key": "custom_question",
            "title": q_clean,
            "verdict": "hole",
            "reason": out_of_scope_reason,
            "quote": "",
            "quote_verified": False,
            "confidence": 0.4,
            "extraction_mode": "rules",
            "note": note,
        }

    coverage_items = coverage if coverage is not None else extract_coverage(policy_text)
    exclusion_items = exclusions if exclusions is not None else extract_exclusions(policy_text)
    coverage_cats = {c["category"] for c in coverage_items}
    exclusions_by_cat: Dict[str, List[Dict]] = {}
    for exc in exclusion_items:
        exclusions_by_cat.setdefault(exc["category"], []).append(exc)

    sentences = split_sentences(policy_text)
    cat_keywords_map = dict(CATEGORY_RULES)

    matched_cat: Optional[str] = None
    policy_Lookup_kws: List[str] = []
    for cat, q_kws, p_kws in _QUESTION_INTENT_RULES:
        if any(kw in q_low for kw in q_kws):
            matched_cat = cat
            policy_Lookup_kws = p_kws
            break

    if matched_cat is None:
        return {
            "event_key": "custom_question",
            "title": q_clean,
            "verdict": "hole",
            "reason": (
                "Полис об этом прямо молчит (подходящий пункт не найден): "
                "исход зависит от трактовки страховой и полных правил страхования."
            ),
            "quote": "",
            "quote_verified": False,
            "confidence": 0.35,
            "extraction_mode": "rules",
            "note": note,
        }

    # Специальные узкие исключения в тексте (износ/поломка, такси/каршеринг, невписанный водитель, доп. оборудование, УТС)
    if matched_cat in {"wear", "commercial", "unlisted_driver", "extra_equipment", "uts_moral"}:
        exc_quote = _find_policy_sentence(sentences, EXCLUSION_MARKERS, policy_Lookup_kws)
        if exc_quote:
            return {
                "event_key": "custom_question",
                "title": q_clean,
                "verdict": "denied",
                "reason": "В полисе есть прямое исключение для этой ситуации — в выплате откажут.",
                "quote": exc_quote,
                "quote_verified": verify_quote_in_policy(exc_quote, policy_text),
                "confidence": 0.9,
                "extraction_mode": "rules",
                "note": note,
            }
        return {
            "event_key": "custom_question",
            "title": q_clean,
            "verdict": "hole",
            "reason": "В тексте полиса нет явного пункта по этой ситуации — исход зависит от правил страховой.",
            "quote": "",
            "quote_verified": False,
            "confidence": 0.45,
            "extraction_mode": "rules",
            "note": note,
        }

    cat_title = COVERAGE_TITLES.get(matched_cat, matched_cat)
    lookup_kws = policy_Lookup_kws or cat_keywords_map.get(matched_cat, [])

    if matched_cat in exclusions_by_cat:
        exc_item = exclusions_by_cat[matched_cat][0]
        quote = exc_item.get("original", "")
        human = exc_item.get("human") or f"Событие попадает под исключение («{cat_title}»)."
        return {
            "event_key": "custom_question",
            "title": q_clean,
            "verdict": "denied",
            "reason": f"В выплате откажут ({cat_title}): {human}",
            "quote": quote,
            "quote_verified": verify_quote_in_policy(quote, policy_text),
            "confidence": 0.9,
            "extraction_mode": "rules",
            "note": note,
        }

    if matched_cat in coverage_cats:
        cov_quote = _find_policy_sentence(
            sentences,
            COVERAGE_MARKERS,
            lookup_kws,
            forbid_markers=EXCLUSION_MARKERS,
        )
        return {
            "event_key": "custom_question",
            "title": q_clean,
            "verdict": "paid",
            "reason": f"Случай подпадает под покрытие «{cat_title}» в вашем полисе (с учётом франшизы и лимитов).",
            "quote": cov_quote,
            "quote_verified": verify_quote_in_policy(cov_quote, policy_text),
            "confidence": 0.85 if cov_quote else 0.7,
            "extraction_mode": "rules",
            "note": note,
        }

    return {
        "event_key": "custom_question",
        "title": q_clean,
        "verdict": "hole",
        "reason": (
            f"Полис об этом молчит: по категории «{cat_title}» нет ни явного покрытия, "
            "ни исключения («дыра», исход зависит от трактовки страховой)."
        ),
        "quote": "",
        "quote_verified": False,
        "confidence": 0.5,
        "extraction_mode": "rules",
        "note": note,
    }


def answer_policy_question(
    policy_text: str,
    question: str,
    coverage: Optional[List[Dict]] = None,
    exclusions: Optional[List[Dict]] = None,
    llm_client: Any = None,
) -> Dict[str, Any]:
    """Отвечает на свободный вопрос клиента: GigaChat + verify цитаты → rule-based фолбэк."""
    client = llm_client if llm_client is not None else gigachat
    note = ""

    if getattr(client, "enabled", False):
        user_prompt = (
            f"ТЕКСТ ПОЛИСА:\n{policy_text[:12_000]}\n\n"
            f"ВОПРОС КЛИЕНТА:\n{question.strip()}"
        )
        try:
            raw = client.chat(CUSTOM_QUESTION_SYSTEM_PROMPT, user_prompt, temperature=0.1)
            data = _parse_json(raw)
            verdict = _clamp_verdict(data.get("verdict"))
            title = (str(data.get("event") or "").strip()) or question.strip()
            reason = (str(data.get("reason") or "").strip()) or (
                "Полис об этом молчит, исход зависит от трактовки страховой."
            )
            raw_quote = str(data.get("quote") or "").strip()
            confidence = _clamp_confidence(data.get("confidence"), default=0.6)

            if raw_quote:
                if verify_quote_in_policy(raw_quote, policy_text):
                    quote = raw_quote
                    quote_verified = True
                else:
                    # Анти-галлюцинация: модель привела неточную или выдуманную цитату
                    quote = ""
                    quote_verified = False
                    confidence = min(confidence, 0.5)
                    note = "Цитата модели не совпала дословно с текстом полиса и была скрыта (verify)"
            else:
                quote = ""
                quote_verified = False

            return {
                "event_key": "custom_question",
                "title": title,
                "verdict": verdict,
                "reason": reason,
                "quote": quote,
                "quote_verified": quote_verified,
                "confidence": confidence,
                "extraction_mode": "llm",
                "note": note,
            }
        except (GigaChatError, ValueError, KeyError, TypeError) as exc:
            note = f"GigaChat недоступен ({type(exc).__name__}) — использован rule-based фолбэк"

    return answer_question_rule_based(
        policy_text=policy_text,
        question=question,
        coverage=coverage,
        exclusions=exclusions,
        note=note,
    )

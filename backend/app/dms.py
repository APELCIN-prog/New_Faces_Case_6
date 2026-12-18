"""Разбор программ ДМС по явным формулировкам документа, без передачи в LLM."""
import re

from app.services.auditor import load_base_rules
from app.services.scorer import _verdict_band

PRODUCT = re.compile(r"\bдмс\b|добровольн\w*\s+медицинск\w*\s+страхован", re.I)
PATTERNS = {
    "outpatient": r"амбулаторн|поликлинич|поликлиник|при[её]м\w* (?:врача|терапевта|специалист)|консультаци\w* (?:врач|специалист)",
    "lab": r"лабораторн|\bанализ(?:ы|ов|а)?\b",
    "imaging": r"\b(?:мрт|кт)\b|томограф",
    "ambulance": r"скор\w* (?:медицинск\w* )?помощ",
    "hospital": r"госпитализац|\bстационар",
    "home_visit": r"(?:врач\w*|терапевт\w*|помощ\w*) на дом",
    "dental": r"стоматолог|лечени\w* зуб|зубн\w* бол|имплантаци\w* зуб|протезировани\w* зуб",
    "telemedicine": r"телемедицин|онлайн[- ]консультац|дистанционн\w* консультац",
}
RULES = {key: re.compile(pattern, re.I) for key, pattern in PATTERNS.items()}
EXCLUDED = re.compile(
    r"\bне\s+(?:вход|включ|предусмотр|оплач|покрыв|возмещ|оказыва|распростран|явля|предостав|подлеж)"
    r"|\bбез стоматолог|\bисключ(?:ени|а|[её]н)|\bза исключением|\bкроме\b|\bотсутству", re.I
)
COVERED = re.compile(
    r"\b(?:включ|доступн|покрыва|покрыт|предусмотр|оплач|возмеща|вход(?:ит|ят)|предоставля|оказыва|гарантиру)"
    r"|перечень (?:медицинских )?услуг|объ[её]м (?:медицинской )?помощи", re.I
)
LIMIT = re.compile(
    r"согласова|направлени|на территории|ограничен\w* до|по показани|только|лимит|в пределах|до \d|не более|экстренн|планов|при условии|за исключением|\bкроме\b", re.I
)
EVENTS = {
    "dental": "Обращение к стоматологу",
    "imaging": "Врач назначил томографию",
    "home_visit": "Вызов врача на дом",
    "hospital": "Понадобилась госпитализация",
    "telemedicine": "Онлайн-консультация",
}
UNKNOWN = "Не удалось подтвердить покрытие по тексту. Уточните условия у страховщика."
NO_TERMS = "Не нашли перечень услуг. Загрузите программу ДМС с условиями покрытия или вставьте её текст."


def matches(text):
    medical = PRODUCT.search(text)
    auto = re.search(r"\b(?:каско|осаго)\b", text[:2000], re.I)
    if medical or auto:
        return bool(medical and (not auto or medical.start() < auto.start()))
    # Приложения к договорам ДМС иногда содержат только перечень услуг.
    return sum(bool(rule.search(text)) for rule in RULES.values()) >= 2


def _clauses(text):
    """Переносим смысл заголовка на список. Отдельное отрицание важнее заголовка."""
    section = None
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+(?:\.\d+)*[.)]|[•–—*-])\s*", "", line.strip())
        if not line:
            section = None
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            # В одном предложении могут перечисляться и услуги, и исключения.
            parts = re.split(
                r";\s*|,\s+(?:но |а |однако |(?=не (?:вход|включ|оплач|покрыв)|исключ)"
                r"|(?=[^,;]{1,60}\s+(?:не (?:вход|включ|оплач|покрыв)|исключ[её]н)))",
                sentence, flags=re.I,
            )
            local = section
            for part in parts:
                if not part:
                    continue
                negative = EXCLUDED.search(part)
                positive = COVERED.search(part)
                keys = [k for k, pattern in RULES.items() if pattern.search(part)]
                if not keys:
                    if part.endswith(":") or part.isupper() or re.fullmatch(
                        r"(?:исключения|покрытие|включено|не покрывается|программа включает)", part, re.I
                    ):
                        section = local = ("excluded" if negative else "covered" if positive else None)
                    continue
                if not negative and not positive and LIMIT.search(part) and not local:
                    local = "conditional"
                if negative:
                    state = "excluded"
                    if positive and positive.start() < negative.start() and LIMIT.search(part):
                        state = "conditional"
                elif positive:
                    state = "covered"
                else:
                    state = local
                if not state:
                    continue
                local = state
                for key in keys:
                    yield key, state, part.strip()


def analyze(text):
    services = {
        item["category"]: dict(item, status="missing", quotes=[], limited=False)
        for item in load_base_rules()["dms"]["standard_coverage"]
    }
    exclusions = []
    for key, state, quote in _clauses(text):
        item = services[key]
        # Отдельная процедура может быть исключена при включённой стоматологии.
        partial = key == "dental" and state == "excluded" and re.search(
            r"имплантаци|протезировани", quote, re.I
        ) and not re.search("стоматолог", quote, re.I)
        if partial:
            item["limited"] = True
        elif item["status"] in ("missing", state):
            item["status"] = state
        else:
            item["status"] = "conditional"
        item["limited"] |= bool(LIMIT.search(quote)) or state == "conditional"
        if quote in item["quotes"] or len(item["quotes"]) >= 10:
            continue
        item["quotes"].append(quote)
        if state == "excluded":
            exclusions.append(dict(id=len(exclusions) + 1, category=key, original=quote,
                                   human=f"{item['title']} — в договоре есть исключение."))
    for item in services.values():
        if item["status"] == "missing" and item["quotes"]:
            item["status"] = "conditional"
    return {
        "services": list(services.values()),
        "coverage": [dict(category=s["category"], title=s["title"])
                     for s in services.values() if s["status"] == "covered"],
        "exclusions": exclusions,
    }


def score(services):
    # Из 10 вычитаем 2 за амбулаторную помощь и по 1 за остальные группы.
    deductions = []
    totals = {"coverage": 0, "exclusions": 0}
    available = any(s["quotes"] for s in services)
    for service in services:
        if not available or service["status"] == "covered":
            continue
        excluded = service["status"] == "excluded"
        source = "exclusions" if excluded else "coverage"
        points = 2 if service["category"] == "outpatient" else 1
        totals[source] += points
        deductions.append(dict(source=source, severity="medium" if points == 2 else "low",
                               points=-points, category=service["category"], reason=service["title"]))
    value = 10 - sum(totals.values()) if available else None
    level = _verdict_band(value)[0] if available else None
    return dict(
        score=value, level=level, verdict=None, product="dms", deductions=deductions,
        breakdown=dict(coverage_penalty=totals["coverage"], exclusions_penalty=totals["exclusions"],
                       price_penalty=0, price_note="Цена ДМС не оценивается.",
                       coverage_note="Оценка по восьми группам услуг." if available else "Полнота не оценивалась.",
                       exclusions_note="За одну услугу баллы снимаются только один раз."),
        premium_comparison={"found": False}, extraction_mode="rules", note="" if available else NO_TERMS,
    )


def simulate(services, question=None, event_key=None):
    by_key = {s["category"]: s for s in services}
    if question:
        keys = [k for k, pattern in RULES.items() if pattern.search(question)]
        if len(keys) != 1:
            return [dict(event_key="custom", product="dms", extraction_mode="rules", title=question, verdict="hole",
                         reason="Укажите одну услугу, например стоматологию, МРТ или вызов врача на дом.")]
        event_key = keys[0]
    results = []
    for key in ([event_key] if event_key else EVENTS):
        item = by_key[key]
        state = item["status"]
        verdict, reason = "hole", UNKNOWN
        if state == "covered":
            verdict, reason = "paid", "Эта группа услуг входит в программу. Сверьте конкретную процедуру с условиями договора."
            if item["limited"]:
                verdict, reason = "hole", "Услуга включена с условиями. Проверьте ограничения в пункте программы."
        elif state == "excluded":
            verdict, reason = "denied", "Для этой группы услуг указано исключение. Проверьте, на какие случаи оно распространяется."
        elif state == "conditional":
            reason = "Условия неоднозначны. Уточните у страховщика, входит ли ваша процедура в программу."
        quote = "\n".join(item["quotes"])
        results.append(dict(event_key=key, product="dms", extraction_mode="rules", title=question or EVENTS[key], verdict=verdict, reason=reason,
                            quote=quote, quote_verified=len(item["quotes"]) == 1))
    return results


def compare(left, right, label_a, label_b):
    rows, a_worse, b_worse = [], [], []
    for a, b in zip(left, right):
        sa, sb = a["status"], b["status"]
        winner = "equal"
        verdict = f"{a['title']} — статус покрытия совпадает."
        changed = sa != sb or a["limited"] != b["limited"] or (
            a["limited"] and a["quotes"] != b["quotes"]
        )
        if changed:
            verdict = f"{a['title']} — проверьте условия обоих полисов."
            if "covered" in (sa, sb) and sa != sb:
                winner = "a" if sa == "covered" else "b"
                name = label_a if winner == "a" else label_b
                verdict = f"{a['title']} — включено в «{name}»."
                (b_worse if winner == "a" else a_worse).append(verdict)
        rows.append(dict(category=a["category"], title=a["title"], winner=winner, verdict=verdict, differs=changed,
                         policy_a_status=sa, policy_b_status=sb, service_a=a, service_b=b))
    return dict(label_a=label_a, label_b=label_b, categories=rows, a_worse_in=a_worse,
                b_worse_in=b_worse, extraction_mode="rules",
                summary=f"Групп услуг с подтверждённым покрытием в «{label_a}» — "
                        f"{sum(s['status'] == 'covered' for s in left)}, "
                        f"в «{label_b}» — {sum(s['status'] == 'covered' for s in right)}.")

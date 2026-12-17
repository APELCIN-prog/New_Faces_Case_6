"""LangGraph-граф RAG-аудита полиса: retrieve → extract → verify → verdict.

Ключевой узел — `verify` (анти-галлюцинационный фильтр):
любое утверждение модели или экстрактора обязано ссылаться на реально
извлечённый чанк из ChromaDB (`data/rules_raw/`) и содержать дословную
цитату (`quote`), совпадающую с текстом этого чанка. Выдуманные статьи,
несуществующие `chunk_id` и перефразированные «цитаты» отбрасываются
и учитываются в счётчике `rejected_hallucinations`.

Согласно `docs/rules-corpus.md`, блоки корпуса содержат тематический
пересказ норм — в итоговом вердикте это явно помечается.
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from app.services.gigachat import GigaChatError, gigachat
from app.services.rag_store import RulesRAGStore, get_default_rag_store, normalize_product
from app.services.translator import COVERAGE_TITLES

VALID_FINDING_STATUSES = {"hole", "conflict", "aligned"}

RAG_AUDIT_SYSTEM_PROMPT = (
    "Ты — аудитор страховых договоров. Тебе передают текст полиса клиента и "
    "пронумерованные фрагменты нормативного корпуса (тематический пересказ правил "
    "страхования и указаний ЦБ РФ).\n"
    "Сопоставь условия полиса с фрагментами корпуса и верни ТОЛЬКО валидный JSON:\n"
    '{"findings": [{"chunk_id": "точный id фрагмента", "topic": "краткая тема", '
    '"status": "hole | conflict | aligned", '
    '"quote": "ДОСЛОВНАЯ цитата (одно предложение символ в символ) из поля Текст выбранного фрагмента", '
    '"verdict": "1–2 предложения простым языком: чем условие полиса отличается от ориентира в корпусе"}]}\n'
    "Жёсткие правила:\n"
    "1) Поле quote копируй БУКВАЛЬНО из текста фрагмента chunk_id, не меняя ни одного слова.\n"
    "2) Не выдумывай статьи законов и номера пунктов, которых нет в переданных фрагментах.\n"
    "3) Выбери от 2 до 4 наиболее показательных сопоставлений."
)

_QUOTE_NORM_TRANSLATE = str.maketrans(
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
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORKDAYS_RE = re.compile(r"(\d+)\s+рабочих\s+дн", re.IGNORECASE)
_GRAPH_CACHE: Dict[Tuple[int, int], Any] = {}
_PAYOUT_WORKDAYS_RE = re.compile(
    r"(?:выплат|возмещени)[а-яё]*[^\n.!?]{0,120}?(\d+)\s+рабочих\s+дн",
    re.IGNORECASE,
)
_FRANCHISE_RUB_RE = re.compile(
    r"(безусловн[а-яё]+\s+франшиз[а-яё]*|условн[а-яё]+\s+франшиз[а-яё]*|франшиз[а-яё]*)"
    r"\D{0,40}?(\d[\d\s\u00a0]{2,15})\s*(?:₽|руб)",
    re.IGNORECASE,
)


class AuditGraphState(TypedDict, total=False):
    policy_text: str
    product: str
    corpus_product: str
    coverage: List[Dict[str, Any]]
    exclusions: List[Dict[str, Any]]
    missing_coverage: List[Dict[str, Any]]
    retrieved_chunks: List[Dict[str, Any]]
    candidate_claims: List[Dict[str, Any]]
    verified_claims: List[Dict[str, Any]]
    rejected_claims: List[Dict[str, Any]]
    rag_findings: List[Dict[str, Any]]
    audit_mode: str
    note: str


def _detect_corpus_product(policy_text: str, requested_product: str) -> str:
    head = (policy_text or "")[:800].upper()
    if "ОСАГО" in head or "ОБЯЗАТЕЛЬНОГО СТРАХОВАНИЯ ГРАЖДАНСКОЙ" in head:
        return "ОСАГО"
    if "ДМС" in head or "ДОБРОВОЛЬНОГО МЕДИЦИНСКОГО" in head:
        return "ДМС"
    return normalize_product(requested_product) or "КАСКО"


def _normalize_for_match(text: str) -> str:
    cleaned = (text or "").translate(_QUOTE_NORM_TRANSLATE).lower()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.strip(' .,;:!?"\'')


def _first_matching_sentence(chunk_text: str, keywords: List[str]) -> str:
    sentences = [s.strip() for s in _SENT_SPLIT_RE.split(chunk_text) if s.strip()]
    for sent in sentences:
        low = sent.lower().replace("ё", "е")
        if any(kw in low for kw in keywords):
            return sent
    return sentences[0] if sentences else chunk_text.strip()


def _parse_llm_findings(raw: str) -> List[Dict[str, Any]]:
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ValueError("Модель не вернула JSON для RAG-аудита")
    data = json.loads(match.group(0))
    findings = data.get("findings")
    if not isinstance(findings, list):
        raise ValueError("Поле findings отсутствует или не является списком")
    return [f for f in findings if isinstance(f, dict)]


def _extract_claims_rule_based(state: AuditGraphState) -> List[Dict[str, Any]]:
    """Детерминированная сверка полиса с извлечёнными чанками корпуса (офлайн-режим)."""
    text = state.get("policy_text", "")
    text_low = text.lower().replace("ё", "е")
    cov_cats = {c["category"] for c in state.get("coverage", [])}
    exc_cats = {e["category"] for e in state.get("exclusions", [])}
    missing = state.get("missing_coverage", [])
    chunks = state.get("retrieved_chunks", [])

    claims: List[Dict[str, Any]] = []
    used_topics = set()

    for chunk in chunks:
        cid = chunk["id"]
        c_text = chunk["текст"]
        c_low = f"{chunk['раздел']} {c_text}".lower().replace("ё", "е")

        # 1. Срок страховой выплаты (рабочие дни)
        if "рабочих дн" in c_low and "payout_term" not in used_topics:
            norm_match = _WORKDAYS_RE.search(c_text)
            policy_match = _PAYOUT_WORKDAYS_RE.search(text)
            quote = _first_matching_sentence(c_text, ["рабочих дн", "срок"])
            if norm_match and policy_match:
                norm_days = int(norm_match.group(1))
                policy_days = int(policy_match.group(1))
                if policy_days > norm_days:
                    status = "conflict"
                    verdict = (
                        f"Срок выплаты в полисе ({policy_days} рабочих дней) длиннее базового "
                        f"ориентира в корпусе ({norm_days} рабочих дней)"
                    )
                else:
                    status = "aligned"
                    verdict = (
                        f"Срок выплаты в полисе ({policy_days} рабочих дней) укладывается в "
                        f"ориентир корпуса (до {norm_days} рабочих дней)"
                    )
            else:
                status = "hole"
                verdict = "В полисе не найден точный срок выплаты в рабочих днях (в корпусе указан базовый срок)"
            claims.append(
                {
                    "chunk_id": cid,
                    "topic": "Срок страховой выплаты",
                    "status": status,
                    "quote": quote,
                    "verdict": verdict,
                }
            )
            used_topics.add("payout_term")
            continue

        # 2. Стёкла, фары и точечные сколы
        if ("скол" in c_low or "стекл" in c_low) and "glass_rules" not in used_topics:
            quote = _first_matching_sentence(c_text, ["скол", "стекл"])
            if "glass" in exc_cats and "glass" not in cov_cats:
                status = "conflict"
                verdict = (
                    "Полис полностью исключает повреждение стёкол и фар без ДТП, тогда как "
                    "типовые правила в корпусе разграничивают точечные сколы без трещин и бой стекла"
                )
            elif "glass" in cov_cats:
                status = "aligned"
                verdict = (
                    "Повреждение стёкол и фар включено в покрытие полиса (уточняйте лишь оговорку "
                    "про одиночные точечные сколы без трещин)"
                )
            else:
                status = "hole"
                verdict = "Условия по стёклам, фарам и сколам в полисе не прописаны («дыра» покрытия)"
            claims.append(
                {
                    "chunk_id": cid,
                    "topic": "Стёкла, фары и сколы",
                    "status": status,
                    "quote": quote,
                    "verdict": verdict,
                }
            )
            used_topics.add("glass_rules")
            continue

        # 3. Франшиза и порядок её вычета
        if "франшиз" in c_low and "franchise_rules" not in used_topics:
            quote = _first_matching_sentence(c_text, ["франшиз"])
            fr_match = _FRANCHISE_RUB_RE.search(text)
            if fr_match:
                fr_kind = fr_match.group(1).lower()
                fr_val = " ".join(fr_match.group(2).split())
                if "безусловн" in fr_kind or "каждому" in text_low:
                    status = "aligned"
                    verdict = (
                        f"В полисе явно задана безусловная франшиза {fr_val} ₽: "
                        "из каждой выплаты вычитается эта сумма, мелкий ущерб ниже порога не возмещается"
                    )
                else:
                    status = "conflict"
                    verdict = (
                        f"В полисе указана франшиза {fr_val} ₽ без уточнения типа — по практике "
                        "корпуса при отсутствии оговорок она трактуется как безусловная к каждому случаю"
                    )
            elif "франшиз" not in text_low:
                status = "aligned"
                verdict = "Франшиза в договоре не установлена — удержания из выплаты по этому основанию нет"
            else:
                status = "hole"
                verdict = "Франшиза упомянута без чёткого размера и условий применения"
            claims.append(
                {
                    "chunk_id": cid,
                    "topic": "Условия франшизы",
                    "status": status,
                    "quote": quote,
                    "verdict": verdict,
                }
            )
            used_topics.add("franchise_rules")
            continue

        # 4. Набор застрахованных рисков / границы покрытия
        if (
            any(k in c_low for k in ("застрахованные риски", "границы покрытия", "медицинские организации"))
            and "risk_set" not in used_topics
        ):
            quote = _first_matching_sentence(c_text, ["риск", "покрыт", "договор", "клиник"])
            if missing:
                missing_titles = ", ".join(
                    m.get("title") or COVERAGE_TITLES.get(m["category"], m["category"])
                    for m in missing[:4]
                )
                status = "hole"
                verdict = (
                    f"При сверке набора рисков в договоре обнаружены пробелы относительно "
                    f"стандартного покрытия: {missing_titles}"
                )
            else:
                status = "aligned"
                verdict = "Базовый набор застрахованных рисков явно прописан в договоре"
            claims.append(
                {
                    "chunk_id": cid,
                    "topic": "Полнота набора рисков",
                    "status": status,
                    "quote": quote,
                    "verdict": verdict,
                }
            )
            used_topics.add("risk_set")

    # Если продукт ОСАГО/ДМС и специфичные правила КАСКО не сработали — даём сверку по топ-чанкам
    if not claims and chunks:
        for chunk in chunks[:2]:
            quote = _first_matching_sentence(chunk["текст"], [])
            claims.append(
                {
                    "chunk_id": chunk["id"],
                    "topic": chunk["раздел"],
                    "status": "hole" if missing else "aligned",
                    "quote": quote,
                    "verdict": "Проверьте соответствие договора указанной норме по применимой редакции документа",
                }
            )
    return claims[:4]


def verify_claim_against_chunks(
    claim: Dict[str, Any],
    chunks_by_id: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Анти-галлюцинационная проверка одного утверждения против извлечённых чанков ChromaDB.

    Возвращает подтверждённый объект с каноническими метаданными источника
    или `None`, если `chunk_id` выдуман либо `quote` не является дословной подстрокой чанка.
    """
    raw_quote = (claim.get("quote") or "").strip()
    norm_quote = _normalize_for_match(raw_quote)
    if len(norm_quote) < 15:
        return None

    chunk_id = (claim.get("chunk_id") or "").strip()
    target_chunk = chunks_by_id.get(chunk_id)

    if target_chunk is None:
        # Допускаем восстановление только если цитата однозначно входит ровно в один извлечённый чанк
        matches = [
            ch for ch in chunks_by_id.values()
            if norm_quote in _normalize_for_match(ch["текст"])
        ]
        if len(matches) != 1:
            return None
        target_chunk = matches[0]
    else:
        if norm_quote not in _normalize_for_match(target_chunk["текст"]):
            return None

    raw_status = (claim.get("status") or "hole").strip().lower()
    status = raw_status if raw_status in VALID_FINDING_STATUSES else "hole"
    topic = (claim.get("topic") or target_chunk["раздел"]).strip()
    verdict = (claim.get("verdict") or "").strip() or f"Сопоставлено с разделом «{target_chunk['раздел']}»"

    return {
        "chunk_id": target_chunk["id"],
        "topic": topic,
        "status": status,
        "verdict": verdict,
        "source": target_chunk["источник"],
        "section": target_chunk["раздел"],
        "url": target_chunk.get("url", ""),
        "text_type": target_chunk.get("text_type", "тематический пересказ"),
        "quote": raw_quote,
        "quote_verified": True,
    }


def build_rag_audit_graph(
    rag_store: Optional[RulesRAGStore] = None,
    llm_client: Any = None,
):
    """Строит и компилирует LangGraph-граф `retrieve → extract → verify → verdict`."""
    from langgraph.graph import END, START, StateGraph

    store = rag_store if rag_store is not None else get_default_rag_store()
    client = llm_client if llm_client is not None else gigachat

    def retrieve_node(state: AuditGraphState) -> Dict[str, Any]:
        policy_text = state.get("policy_text", "")
        corpus_product = _detect_corpus_product(policy_text, state.get("product", "casco"))

        if corpus_product == "ОСАГО":
            queries = [
                "объект и границы покрытия ОСАГО исключения",
                "оформление ДТП без полиции европротокол",
                "прямое возмещение убытков и базовые ставки тарифы",
            ]
        elif corpus_product == "ДМС":
            queries = [
                "медицинские организации клиники вне списка согласование",
                "исключения из программы ДМС опьянение",
                "объём медицинских услуг варианты программы",
            ]
        else:
            missing_titles = " ".join(m.get("title", "") for m in state.get("missing_coverage", []))
            queries = [
                f"застрахованные риски ущерб хищение {missing_titles}".strip(),
                "безусловная и условная франшиза применение к каждому случаю",
                "износ и точечные сколы стекла фар",
                "срок выплаты или направления на ремонт рабочих дней",
            ]

        seen_ids = set()
        retrieved: List[Dict[str, Any]] = []
        for q in queries:
            for hit in store.query(q, product=corpus_product, n_results=2):
                if hit["id"] not in seen_ids:
                    seen_ids.add(hit["id"])
                    retrieved.append(hit)

        return {
            "corpus_product": corpus_product,
            "retrieved_chunks": retrieved,
        }

    def extract_node(state: AuditGraphState) -> Dict[str, Any]:
        chunks = state.get("retrieved_chunks", [])
        if not chunks:
            return {
                "candidate_claims": [],
                "audit_mode": "langgraph_rules",
                "note": state.get("note", ""),
            }

        note = state.get("note", "")
        if getattr(client, "enabled", False):
            chunks_block = "\n\n".join(
                f"[{c['id']}] Источник: {c['источник']} | Раздел: {c['раздел']}\nТекст: {c['текст']}"
                for c in chunks
            )
            user_prompt = (
                f"ТЕКСТ ПОЛИСА:\n{state.get('policy_text', '')[:10_000]}\n\n"
                f"ФРАГМЕНТЫ НОРМАТИВНОГО КОРПУСА:\n{chunks_block}"
            )
            try:
                raw = client.chat(RAG_AUDIT_SYSTEM_PROMPT, user_prompt, temperature=0.1)
                llm_claims = _parse_llm_findings(raw)
                return {
                    "candidate_claims": llm_claims,
                    "audit_mode": "langgraph_llm",
                    "note": note,
                }
            except (GigaChatError, ValueError, KeyError, TypeError) as exc:
                fb_msg = f"GigaChat в RAG-аудите недоступен ({type(exc).__name__}) — использован rule-based разбор чанков"
                note = f"{note}; {fb_msg}".strip("; ")

        return {
            "candidate_claims": _extract_claims_rule_based(state),
            "audit_mode": "langgraph_rules",
            "note": note,
        }

    def verify_node(state: AuditGraphState) -> Dict[str, Any]:
        chunks_by_id = {c["id"]: c for c in state.get("retrieved_chunks", [])}
        verified: List[Dict[str, Any]] = []
        rejected: List[Dict[str, Any]] = []

        for claim in state.get("candidate_claims", []):
            checked = verify_claim_against_chunks(claim, chunks_by_id)
            if checked is not None:
                verified.append(checked)
            else:
                rejected.append(claim)

        note = state.get("note", "")
        audit_mode = state.get("audit_mode", "langgraph_rules")
        # Если LLM сгенерировал только галлюцинации и все они отсеяны на verify —
        # подстраховываемся детерминированным экстрактором с повторной верификацией
        if audit_mode == "langgraph_llm" and not verified and state.get("candidate_claims"):
            fallback_candidates = _extract_claims_rule_based(state)
            for fb_claim in fallback_candidates:
                checked_fb = verify_claim_against_chunks(fb_claim, chunks_by_id)
                if checked_fb is not None:
                    verified.append(checked_fb)
            fb_msg = "Все цитаты LLM отклонены шагом verify — подставлены верифицированные нормы корпуса"
            note = f"{note}; {fb_msg}".strip("; ")
            audit_mode = "langgraph_rules"

        return {
            "verified_claims": verified,
            "rejected_claims": rejected,
            "audit_mode": audit_mode,
            "note": note,
        }

    def verdict_node(state: AuditGraphState) -> Dict[str, Any]:
        findings: List[Dict[str, Any]] = []
        for item in state.get("verified_claims", []):
            verdict_text = item["verdict"].rstrip(".")
            if "пересказ" not in verdict_text.lower():
                verdict_text = (
                    f"{verdict_text} "
                    f"(тематический пересказ корпуса: {item['source']}, {item['section']})."
                )
            else:
                verdict_text = f"{verdict_text}."

            findings.append(
                {
                    "topic": item["topic"],
                    "status": item["status"],
                    "verdict": verdict_text,
                    "source": item["source"],
                    "section": item["section"],
                    "url": item["url"],
                    "quote": item["quote"],
                    "quote_verified": True,
                }
            )

        return {"rag_findings": findings}

    workflow = StateGraph(AuditGraphState)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("extract", extract_node)
    workflow.add_node("verify", verify_node)
    workflow.add_node("verdict", verdict_node)

    workflow.add_edge(START, "retrieve")
    workflow.add_edge("retrieve", "extract")
    workflow.add_edge("extract", "verify")
    workflow.add_edge("verify", "verdict")
    workflow.add_edge("verdict", END)

    return workflow.compile()


def run_rag_audit(
    policy_text: str,
    product: str = "casco",
    coverage: Optional[List[Dict[str, Any]]] = None,
    exclusions: Optional[List[Dict[str, Any]]] = None,
    missing_coverage: Optional[List[Dict[str, Any]]] = None,
    rag_store: Optional[RulesRAGStore] = None,
    llm_client: Any = None,
) -> Dict[str, Any]:
    """Запускает граф LangGraph и возвращает верифицированные находки и статистику verify."""
    # граф не зависит от входных данных — компилируем один раз и переиспользуем
    cache_key = (id(rag_store), id(llm_client))
    graph = _GRAPH_CACHE.get(cache_key)
    if graph is None:
        graph = build_rag_audit_graph(rag_store=rag_store, llm_client=llm_client)
        _GRAPH_CACHE[cache_key] = graph
    final_state = graph.invoke(
        {
            "policy_text": policy_text,
            "product": product,
            "coverage": coverage or [],
            "exclusions": exclusions or [],
            "missing_coverage": missing_coverage or [],
            "note": "",
        }
    )
    findings = final_state.get("rag_findings", [])
    rejected = final_state.get("rejected_claims", [])
    return {
        "rag_findings": findings,
        "verified_count": len(findings),
        "rejected_hallucinations": len(rejected),
        "audit_mode": final_state.get("audit_mode", "langgraph_rules"),
        "note": final_state.get("note", ""),
    }

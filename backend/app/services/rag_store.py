"""Скелет RAG-базы нормативных правил на ChromaDB.

Читает корпус `data/rules_raw/*.txt` (формат зафиксирован в `docs/rules-corpus.md`),
нарезает на трассируемые чанки формата:
    {product, раздел, лимит, текст, источник}
(+ метаданные url, checked_at, text_type, file, id)
и индексирует их в коллекцию ChromaDB с полностью офлайн-безопасными эмбеддингами.
"""
import hashlib
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parents[3]
RULES_RAW_DIR = ROOT_DIR / "data" / "rules_raw"
DEFAULT_CHROMA_DIR = ROOT_DIR / "data" / "chroma_db"
COLLECTION_NAME = "insurance_rules"

_HEADER_RE = re.compile(
    r"^Источник:\s*(?P<source>.+?)\s*\|\s*Проверено:\s*(?P<checked>\d{4}-\d{2}-\d{2})\s*\|\s*URL:\s*(?P<url>https://\S+)\s*$"
)
_META_RE = re.compile(
    r"^Продукт:\s*(?P<product>ОСАГО|КАСКО|ДМС)\s*\|\s*Тип текста:\s*(?P<text_type>.+?)\s*$"
)
_BLOCK_SPLIT_RE = re.compile(r"(?m)^\[([^\n\[\]]+)\]\n")

_LIMIT_PATTERNS = [
    re.compile(
        r"\b\d[\d\s]*(?:тыс\.?|млн)?\s*(?:₽|руб(?:лей|ля|\.)?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b\d+(?:[.,]\d+)?\s*%",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:\d+|десять|пятнадцать|двадцать|тридцать)\s+(?:рабочих\s+|календарных\s+)?(?:дней|дня|суток|часов|часа|месяцев|месяца)\b",
        re.IGNORECASE,
    ),
]

_PRODUCT_ALIASES = {
    "casco": "КАСКО",
    "kasko": "КАСКО",
    "каско": "КАСКО",
    "osago": "ОСАГО",
    "осаго": "ОСАГО",
    "dms": "ДМС",
    "дмс": "ДМС",
}

_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


def normalize_product(product: Optional[str]) -> Optional[str]:
    """Приводит код продукта ('casco'/'КАСКО', 'osago'/'ОСАГО', 'dms'/'ДМС') к каноническому виду."""
    if product is None:
        return None
    cleaned = product.strip()
    if not cleaned:
        return None
    return _PRODUCT_ALIASES.get(cleaned.lower(), cleaned.upper())


def extract_limit_mention(text: str) -> str:
    """Извлекает упоминание денежного, процентного или временного лимита из текста блока."""
    matches: List[str] = []
    for pattern in _LIMIT_PATTERNS:
        for match in pattern.finditer(text):
            candidate = " ".join(match.group(0).split())
            if candidate not in matches:
                matches.append(candidate)
    return "; ".join(matches)


def parse_rules_file(path: Path) -> List[Dict[str, str]]:
    """Разбирает один файл из `data/rules_raw/*.txt` в список чанков."""
    raw = path.read_text(encoding="utf-8")
    parts = raw.split("\n", 2)
    if len(parts) < 3:
        raise ValueError(f"Файл правил {path.name} не содержит шапки и тела документа")

    header_line, meta_line, body = parts
    header_match = _HEADER_RE.match(header_line.strip())
    if not header_match:
        raise ValueError(f"Некорректная первая строка (шапка источника) в {path.name}")

    meta_match = _META_RE.match(meta_line.strip())
    if not meta_match:
        raise ValueError(f"Некорректная вторая строка (метаданные продукта) в {path.name}")

    source = header_match.group("source").strip()
    checked_at = header_match.group("checked").strip()
    url = header_match.group("url").strip()
    product = meta_match.group("product").strip()
    text_type = meta_match.group("text_type").strip()

    blocks = _BLOCK_SPLIT_RE.split(body)
    if len(blocks) < 3 or blocks[0].strip():
        raise ValueError(f"Тело файла {path.name} должно состоять из блоков вида [Раздел]\\nТекст")

    chunks: List[Dict[str, str]] = []
    sections = blocks[1::2]
    texts = blocks[2::2]
    for idx, (section, chunk_text) in enumerate(zip(sections, texts), start=1):
        cleaned_section = section.strip()
        cleaned_text = " ".join(line.strip() for line in chunk_text.strip().splitlines() if line.strip())
        if not cleaned_text:
            continue
        chunks.append(
            {
                "id": f"{path.stem}::{idx}",
                "product": product,
                "раздел": cleaned_section,
                "лимит": extract_limit_mention(cleaned_text),
                "текст": cleaned_text,
                "источник": source,
                "url": url,
                "checked_at": checked_at,
                "text_type": text_type,
                "file": path.name,
            }
        )
    return chunks


def load_raw_rule_chunks(rules_dir: Path = RULES_RAW_DIR) -> List[Dict[str, str]]:
    """Загружает все `.txt`-файлы корпуса правил из `rules_dir`."""
    if not rules_dir.is_dir():
        return []
    chunks: List[Dict[str, str]] = []
    for path in sorted(rules_dir.glob("*.txt")):
        chunks.extend(parse_rules_file(path))
    return chunks


class LocalHashEmbeddingFunction:
    """Детерминированный офлайн-эмбеддер (слова + символьные 3-/4-граммы).

    Не требует доступа к сети и скачивания ONNX-моделей, обеспечивает
    устойчивый поиск по русскоязычным страховым терминам и номерам статей/пунктов.
    """

    def __init__(self, dim: int = 256) -> None:
        if dim <= 0:
            raise ValueError("Размерность эмбеддинга должна быть положительной")
        self.dim = dim

    @staticmethod
    def name() -> str:
        return "local_hash_ngram_v1"

    def _embed_one(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        normalized = (text or "").lower().replace("ё", "е")
        tokens = _TOKEN_RE.findall(normalized)

        features: List[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 2.0))
            if len(tok) >= 4:
                # Префикс помогает склеивать русские словоформы («франшиза» / «франшизы»)
                features.append((f"p:{tok[:5]}", 1.5))
            padded = f"<{tok}>"
            for n in (3, 4):
                if len(padded) >= n:
                    for i in range(len(padded) - n + 1):
                        features.append((f"g{n}:{padded[i:i + n]}", 0.6))

        if not features:
            vec[0] = 1.0
            return vec

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            h = int.from_bytes(digest, "little")
            idx = h % self.dim
            sign = 1.0 if ((h >> 32) & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def __call__(self, input: Sequence[str]) -> List[List[float]]:
        return [self._embed_one(text) for text in input]


class RulesRAGStore:
    """Обёртка над коллекцией ChromaDB для нормативной базы правил."""

    def __init__(
        self,
        persist_dir: Optional[Path] = DEFAULT_CHROMA_DIR,
        collection_name: str = COLLECTION_NAME,
        embedder: Optional[Callable[[Sequence[str]], List[List[float]]]] = None,
    ) -> None:
        self.persist_dir = Path(persist_dir) if persist_dir is not None else None
        self.collection_name = collection_name
        self.embedder = embedder if embedder is not None else LocalHashEmbeddingFunction()
        self._client: Any = None
        self._collection: Any = None

    def _get_collection(self):
        if self._collection is not None:
            return self._collection

        import chromadb

        if self.persist_dir is None:
            self._client = chromadb.EphemeralClient()
        else:
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(self.persist_dir))

        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        return self._collection

    def count(self) -> int:
        return self._get_collection().count()

    def index_chunks(self, chunks: Sequence[Dict[str, str]]) -> int:
        """Идемпотентно загружает список чанков в ChromaDB (upsert)."""
        if not chunks:
            return 0
        collection = self._get_collection()

        ids = [c["id"] for c in chunks]
        # В текст для эмбеддинга включаем раздел + основной текст чанка
        embed_inputs = [f"{c['раздел']}\n{c['текст']}" for c in chunks]
        documents = [c["текст"] for c in chunks]
        embeddings = self.embedder(embed_inputs)
        metadatas = [
            {
                "product": c["product"],
                "раздел": c["раздел"],
                "лимит": c["лимит"],
                "источник": c["источник"],
                "url": c.get("url", ""),
                "checked_at": c.get("checked_at", ""),
                "text_type": c.get("text_type", ""),
                "file": c.get("file", ""),
            }
            for c in chunks
        ]
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return len(chunks)

    def index_directory(self, rules_dir: Path = RULES_RAW_DIR) -> int:
        """Парсит все файлы из `rules_dir` и индексирует их в коллекцию."""
        chunks = load_raw_rule_chunks(rules_dir)
        return self.index_chunks(chunks)

    def query(
        self,
        query_text: str,
        product: Optional[str] = None,
        n_results: int = 3,
    ) -> List[Dict[str, Any]]:
        """Ищет релевантные чанки правил с опциональным фильтром по продукту."""
        if not query_text or not query_text.strip() or n_results <= 0:
            return []

        collection = self._get_collection()
        total = collection.count()
        if total == 0:
            return []

        canonical_product = normalize_product(product)
        where_filter = {"product": canonical_product} if canonical_product else None

        if where_filter is not None:
            filtered = collection.get(where=where_filter, include=[])
            available = len(filtered.get("ids") or [])
            if available == 0:
                return []
        else:
            available = total

        query_embedding = self.embedder([query_text.strip()])
        raw = collection.query(
            query_embeddings=query_embedding,
            n_results=min(n_results, available),
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids_list = (raw.get("ids") or [[]])[0]
        docs_list = (raw.get("documents") or [[]])[0]
        metas_list = (raw.get("metadatas") or [[]])[0]
        dists_list = (raw.get("distances") or [[]])[0]

        results: List[Dict[str, Any]] = []
        for idx, chunk_id in enumerate(ids_list):
            meta = metas_list[idx] if idx < len(metas_list) and metas_list[idx] else {}
            doc = docs_list[idx] if idx < len(docs_list) and docs_list[idx] else ""
            dist = float(dists_list[idx]) if idx < len(dists_list) and dists_list[idx] is not None else 1.0
            results.append(
                {
                    "id": chunk_id,
                    "product": meta.get("product", ""),
                    "раздел": meta.get("раздел", ""),
                    "лимит": meta.get("лимит", ""),
                    "текст": doc,
                    "источник": meta.get("источник", ""),
                    "url": meta.get("url", ""),
                    "checked_at": meta.get("checked_at", ""),
                    "text_type": meta.get("text_type", ""),
                    "file": meta.get("file", ""),
                    "distance": round(dist, 4),
                }
            )
        return results


_default_store_cache: Optional[RulesRAGStore] = None


def get_default_rag_store(rules_dir: Path = RULES_RAW_DIR) -> RulesRAGStore:
    """Возвращает готовый к поиску экземпляр RulesRAGStore.

    Если на диске уже создан индекс `data/chroma_db` (через `scripts/index_rules.py`),
    использует его; иначе поднимает быструю in-memory коллекцию ChromaDB и
    автоматически индексирует `data/rules_raw/`, чтобы чистый клон и CI работали сразу.
    """
    global _default_store_cache
    if _default_store_cache is not None:
        return _default_store_cache

    persist_dir = DEFAULT_CHROMA_DIR if DEFAULT_CHROMA_DIR.exists() else None
    store = RulesRAGStore(persist_dir=persist_dir)
    if store.count() == 0 and rules_dir.is_dir():
        store.index_directory(rules_dir)
    _default_store_cache = store
    return store

"""CLI-скрипт индексации нормативных правил из `data/rules_raw/` в ChromaDB.

Запуск из `backend/`:
    python scripts/index_rules.py
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.rag_store import (  # noqa: E402
    COLLECTION_NAME,
    DEFAULT_CHROMA_DIR,
    RULES_RAW_DIR,
    RulesRAGStore,
    load_raw_rule_chunks,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Индексация корпуса страховых правил (data/rules_raw) в ChromaDB."
    )
    parser.add_argument(
        "--rules-dir",
        type=Path,
        default=RULES_RAW_DIR,
        help="Путь к папке с текстовыми файлами правил (по умолчанию ../data/rules_raw)",
    )
    parser.add_argument(
        "--persist-dir",
        type=Path,
        default=DEFAULT_CHROMA_DIR,
        help="Путь к локальному хранилищу ChromaDB (по умолчанию ../data/chroma_db)",
    )
    parser.add_argument(
        "--collection",
        type=str,
        default=COLLECTION_NAME,
        help=f"Имя коллекции ChromaDB (по умолчанию {COLLECTION_NAME})",
    )
    args = parser.parse_args(argv)

    chunks = load_raw_rule_chunks(args.rules_dir)
    if not chunks:
        print(f"В директории {args.rules_dir} не найдено ни одного чанка правил.", file=sys.stderr)
        return 1

    store = RulesRAGStore(persist_dir=args.persist_dir, collection_name=args.collection)
    indexed = store.index_chunks(chunks)

    by_product = Counter(c["product"] for c in chunks)
    files_count = len({c["file"] for c in chunks})
    product_summary = ", ".join(f"{prod}: {cnt}" for prod, cnt in sorted(by_product.items()))

    print(
        f"Проиндексировано {indexed} чанков из {files_count} файлов "
        f"в коллекцию '{args.collection}' ({args.persist_dir})."
    )
    print(f"По продуктам: {product_summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

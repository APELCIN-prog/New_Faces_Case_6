"""Проверяет, что записи корпуса можно разбить на блоки со ссылками."""

import re
from pathlib import Path
from urllib.parse import urlsplit


def test_rules_corpus_has_traceable_blocks_for_each_product():
    corpus = Path(__file__).resolve().parents[2] / "data" / "rules_raw"
    sources = {}
    for path in corpus.glob("*.txt"):
        header, metadata, body = path.read_text(encoding="utf-8").split("\n", 2)
        source = re.fullmatch(
            r"Источник: .+ \| Проверено: \d{4}-\d{2}-\d{2} \| URL: (https://\S+)", header
        )
        assert source, path.name
        url = source.group(1)
        assert url not in sources, path.name
        product = re.fullmatch(r"Продукт: (ОСАГО|КАСКО|ДМС) \| Тип текста: .+", metadata)
        assert product, path.name
        sources[url] = product.group(1)

        blocks = re.split(r"(?m)^\[([^\n\[\]]+)\]\n", body)
        assert not blocks[0].strip(), path.name
        assert len(blocks) >= 3, path.name
        assert all(chunk.strip() for chunk in blocks[2::2]), path.name

    for product in ("КАСКО", "ДМС"):
        providers = {urlsplit(url).hostname for url, kind in sources.items() if kind == product}
        assert len(providers) >= 2, product
    assert any(urlsplit(url).hostname in {"cbr.ru", "www.cbr.ru"} and product == "ОСАГО"
               for url, product in sources.items())

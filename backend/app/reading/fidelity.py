"""Compara o texto bruto de cada página com o dos blocos.

O texto bruto vem do PDFium, e não do pdfplumber que gerou os blocos: assim um
erro de extração também aparece, em vez de se repetir nos dois lados.
"""

import re
import unicodedata
from collections import Counter, defaultdict

from app.reading.models import Block, PageFidelity


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub("[\u00ad\u200b-\u200d\u2060\ufeff]", "", text)
    return re.sub("[\u2010\u2011\ufffe\x02]", "-", text)


def _split_respaced(lost: list[str], extra: list[str]) -> list[str]:
    """Tira das duas listas as diferenças que são só de espaço ("P 1" e "P1")."""
    respaced = []
    for source, target in ((lost, extra), (extra, lost)):
        for word in list(source):
            available = Counter(target)
            parts, rest = [], word
            while rest:
                part = next(
                    (t for t in sorted(available, key=len, reverse=True)
                     if available[t] and rest.startswith(t)),
                    None,
                )
                if part is None:
                    break
                available[part] -= 1
                parts.append(part)
                rest = rest[len(part):]
            if not rest:
                source.remove(word)
                for part in parts:
                    target.remove(part)
                respaced.append(word)
    return respaced


def _difference(a: list[str], b: list[str]) -> list[str]:
    """Palavras de `a` que sobram em relação a `b`, na ordem original."""
    remaining = Counter(a) - Counter(b)
    result = []
    for word in reversed(a):  # as repetições finais são as que sobram
        if remaining[word] > 0:
            remaining[word] -= 1
            result.append(word)
    return result[::-1]


def compare(raw_pages: list[str], blocks: list[Block]) -> list[PageFidelity]:
    by_page: dict[int, list[str]] = defaultdict(list)
    for block in blocks:
        for fragment in block.fragments:
            by_page[fragment.page].append(fragment.text)
    result = []
    for number, raw in enumerate(raw_pages, start=1):
        raw_words = _normalize(raw).split()
        # "|" separa células no texto das tabelas; não vem do PDF.
        block_words = [w for w in _normalize("\n".join(by_page[number])).split() if w != "|"]
        lost = _difference([w for w in raw_words if w != "|"], block_words)
        extra = _difference(block_words, raw_words)
        respaced = _split_respaced(lost, extra)
        result.append(
            PageFidelity(
                page=number,
                raw_chars=sum(map(len, raw_words)),
                lost_chars=sum(map(len, lost)),
                lost=lost,
                extra=extra,
                respaced=respaced,
            )
        )
    return result

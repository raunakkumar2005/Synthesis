"""Tokenisation and BM25 scoring."""
from __future__ import annotations

import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[^\W_][\w'-]*")
STOPWORDS = frozenset(
    "a an and are as at be been by can could did do does for from had has have how in into is it its may might "
    "of on or our should such than that the their then there these they this to was we were what when where "
    "which while who why will with would".split()
)
SUFFIXES = ("ing", "ed", "es", "s", "e")


def tokens(text: str) -> list[str]:
    return [token for raw in TOKEN_RE.findall(text) if (token := raw.lower()) not in STOPWORDS]


def stem(token: str) -> str:
    """Crude suffix stripping, so "increases" matches "increased"."""
    for suffix in SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def bm25_scores(query: str, texts: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Okapi BM25 of each text against the query; 0 means no shared terms."""
    documents = [Counter(map(stem, tokens(text))) for text in texts]
    lengths = [sum(document.values()) for document in documents]
    average = sum(lengths) / len(lengths) if any(lengths) else 1.0
    scores = [0.0] * len(texts)
    for term in set(map(stem, tokens(query))):
        frequency = sum(term in document for document in documents)
        if not frequency:
            continue
        idf = math.log(1 + (len(texts) - frequency + 0.5) / (frequency + 0.5))
        for index, document in enumerate(documents):
            if count := document[term]:
                scores[index] += idf * count * (k1 + 1) / (count + k1 * (1 - b + b * lengths[index] / average))
    return scores

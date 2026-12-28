"""Splitting documents into passages, choosing the useful ones, and locating quotes."""
from __future__ import annotations

import re
import unicodedata

from ..models import Passage
from .text import bm25_scores

PASSAGE_CHARS = 900
MIN_QUOTE_CHARS = 20
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def split_passages(text: str, page: int | None = None, section: str | None = None) -> list[Passage]:
    """Pack whole sentences into passages of roughly PASSAGE_CHARS characters."""
    passages: list[Passage] = []
    current = ""
    for sentence in SENTENCE_END.split(re.sub(r"\s+", " ", text).strip()):
        # Text without punctuation, such as a table, still has to be divided.
        for start in range(0, len(sentence), PASSAGE_CHARS):
            piece = sentence[start:start + PASSAGE_CHARS]
            if current and len(current) + len(piece) >= PASSAGE_CHARS:
                passages.append(Passage(current, page, section))
                current = ""
            current = f"{current} {piece}".strip()
    if current:
        passages.append(Passage(current, page, section))
    return passages


def best_passages(query: str, passages: list[Passage], limit: int) -> list[Passage]:
    """The passages sharing most with the query, best first. Never pads with unrelated text."""
    scores = bm25_scores(query, [passage.text for passage in passages])
    order = sorted(range(len(passages)), key=scores.__getitem__, reverse=True)
    return [passages[index] for index in order[:limit] if scores[index] > 0]


def select_evidence(query: str, passages: list[Passage], max_chars: int) -> list[Passage]:
    """The opening passage (usually the abstract) plus the best matches, in reading order."""
    if not passages:
        return []
    chosen = [passages[0]]
    used = len(passages[0].text)
    for passage in best_passages(query, passages[1:], limit=20):
        if used + len(passage.text) <= max_chars:
            chosen.append(passage)
            used += len(passage.text)
    return sorted(chosen, key=lambda passage: next(i for i, p in enumerate(passages) if p is passage))


def letters(text: str) -> tuple[str, list[int]]:
    """Letters and digits only, with each one's position in the original text.

    Ignoring everything else makes matching immune to line breaks, hyphenation,
    ligatures and typographic quotes, all of which PDF extraction alters.
    """
    characters: list[str] = []
    positions: list[int] = []
    for index, original in enumerate(text):
        for character in unicodedata.normalize("NFKD", original).casefold():
            if character.isalnum():
                characters.append(character)
                positions.append(index)
    return "".join(characters), positions


def locate_quote(quote: str, passages: list[Passage]) -> tuple[str, Passage] | None:
    """Find a quote in the passages and return the source's own wording, or None."""
    wanted, _ = letters(quote)
    if len(wanted) < MIN_QUOTE_CHARS:
        return None
    for passage in passages:
        haystack, positions = letters(passage.text)
        start = haystack.find(wanted)
        if start >= 0:
            return passage.text[positions[start]:positions[start + len(wanted) - 1] + 1], passage
    return None

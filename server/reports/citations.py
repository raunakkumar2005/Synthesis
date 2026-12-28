"""Finding and validating inline citations such as [s1] or [s1, s4]."""
from __future__ import annotations

import re

CITATION_RE = re.compile(r"\[\s*(s\d+(?:\s*[,;]\s*s\d+)*)\s*\]", re.I)
CITATION_NEEDED = "[citation needed]"


def split_ids(group: str) -> list[str]:
    return [part.strip().lower() for part in re.split(r"[,;]", group)]


def cited_ids(text: str) -> list[str]:
    """Distinct ids cited in the text, in order of appearance."""
    return list(dict.fromkeys(i for match in CITATION_RE.finditer(text) for i in split_ids(match.group(1))))


class CitationCheck:
    """Validates citations across a report and counts what it found.

    This only proves that a cited source exists in the run. It says nothing
    about whether that source supports the claim.
    """

    def __init__(self, valid_ids: set[str]) -> None:
        self._valid_ids = valid_ids
        self.total = 0
        self.invalid_ids: list[str] = []

    def clean(self, text: str) -> str:
        """Drop unknown ids. A claim left with no source is visibly marked,
        so an invented citation is never silently hidden."""

        def replace(match: re.Match[str]) -> str:
            ids = split_ids(match.group(1))
            valid = [i for i in ids if i in self._valid_ids]
            self.total += len(ids)
            self.invalid_ids.extend(i for i in ids if i not in self._valid_ids)
            return f"[{', '.join(valid)}]" if valid else CITATION_NEEDED

        return CITATION_RE.sub(replace, text)

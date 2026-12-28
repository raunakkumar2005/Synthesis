"""Reference lists for Zotero, Mendeley, EndNote and LaTeX: BibTeX and RIS."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from ..models import SUBMITTED_TYPES, Record

BIBTEX_SPECIAL = {char: f"\\{char}" for char in "&%$#_{}"} | {
    "\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
INITIALS = re.compile(r"[^\W\d_]{1,4}")


def inverted_name(name: str) -> str:
    """"Wang HJ" and "Hui J. Wang" both as "Surname, Given"."""
    name = " ".join(name.split())
    if "," in name or " " not in name:
        return name
    first, last = name.rsplit(" ", 1)
    if INITIALS.fullmatch(last) and last.isupper() and not first.isupper():
        return f"{first}, {' '.join(f'{letter}.' for letter in last)}"
    given, surname = first.split(" "), [last]
    while len(given) > 1 and given[-1].islower():  # van der Berg
        surname.insert(0, given.pop())
    return f"{' '.join(surname)}, {' '.join(given)}"


def _public_url(record: Record) -> str:
    return record.url if record.url.startswith(("http://", "https://")) else ""


def _key(record: Record, used: set[str]) -> str:
    surname = inverted_name(record.authors[0]).split(",")[0] if record.authors else ""
    word = next((word for word in re.findall(r"\w+", record.title) if len(word) > 3), "source")
    raw = unicodedata.normalize("NFKD", f"{surname}{record.year or ''}{word}").encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9]", "", raw).lower() or "source"
    key, number = base, 1
    while key in used:
        number += 1
        key = f"{base}{number}"
    used.add(key)
    return key


def _bibtex_value(text: object) -> str:
    return "".join(BIBTEX_SPECIAL.get(char, char) for char in " ".join(str(text).split()))


def _is_article(record: Record) -> bool:
    return record.source_type == "scholarly" and bool(record.venue) and not record.preprint


def to_bibtex(records: Iterable[Record]) -> str:
    used: set[str] = set()
    entries = []
    for record in records:
        fields = {
            "title": f"{{{_bibtex_value(record.title)}}}",  # the extra braces keep capital letters
            "author": " and ".join(_bibtex_value(inverted_name(name)) for name in record.authors),
            "year": record.year, "journal" if _is_article(record) else "howpublished": _bibtex_value(record.venue or ""),
            "doi": record.doi, "url": _public_url(record),
        }
        body = "".join(f"  {name} = {{{value}}},\n" for name, value in fields.items() if value)
        entries.append(f"@{'article' if _is_article(record) else 'misc'}{{{_key(record, used)},\n{body}}}\n")
    return "\n".join(entries)


def to_ris(records: Iterable[Record]) -> str:
    lines: list[str] = []
    for record in records:
        kind = "JOUR" if _is_article(record) else "GEN" if record.source_type in SUBMITTED_TYPES else (
            "UNPB" if record.preprint else "ELEC")
        fields = [
            ("TY", kind), ("TI", record.title), *(("AU", inverted_name(name)) for name in record.authors),
            ("PY", record.year), ("JO" if kind == "JOUR" else "PB", record.venue), ("DO", record.doi), ("UR", _public_url(record)),
        ]
        lines += [f"{tag}  - {' '.join(str(value).split())}" for tag, value in fields if value]
        lines += ["ER  - ", ""]
    return "\r\n".join(lines)

"""Finding citations in a draft and linking them to its reference list.

This is done with rules, not a model, so nothing here can be invented.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..reports.claims import sentence_spans
from ..retrieval.scholar import clean_doi
from .draft import NUMBERED, YEAR, Draft

NUMERIC_MARKER = r"\[\s*\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*\s*\]"
NUMERIC = re.compile(NUMERIC_MARKER)
_UPPER = "A-ZÀ-ÖØ-ÞĀ-Ž"
_NAME = rf"(?:(?:van|von|de|der|den|del|della|di|da|dos|la|le|el|al|bin|ibn|ten|ter|St\.?)[ -])*[{_UPPER}][\w'’-]*\w"
_YEAR = r"(?:(?:1[89]|20)\d{2}[a-z]?|n\.d\.|in press)"
PARENTHESES = re.compile(rf"\(([^()]*\b{_YEAR}[^()]*)\)")
PART_NAME = re.compile(rf"^\W*(?:(?:see|also|e\.g\.|i\.e\.|cf\.?|for example|as cited in|cited in|in|and|but)[\s,:]+)*({_NAME})")
PART_YEARS = re.compile(rf"\b{_YEAR}(?![\d-])")
NARRATIVE = re.compile(
    rf"({_NAME})(?:['’]s)?((?:,?\s+et\s+al\.?|(?:,\s*{_NAME})*,?\s+(?:and|&)\s+(?:{_NAME}|colleagues))?)(?:['’]s?)?\s*$"
)
MONTHS = frozenset("january february march april may june july august september october november december".split())

STATISTIC = re.compile(r"\d+(?:\.\d+)?\s*(?:%|per ?cent)|\b(?:one|two|three)[- ](?:third|quarter|fifth)s?\b|\b\d+(?:\.\d+)?[- ]fold\b", re.I)
ASSERTS_RESEARCH = re.compile(
    r"\b(?:(?:studies|research|evidence|scholars|researchers|literature|surveys?|trials|meta-analys[ei]s)\b[^.]{0,40}\b"
    r"(?:shows?|shown|suggests?|suggested|indicates?|indicated|demonstrates?|demonstrated|found|finds?|argues?|argued|reports?|reported|confirms?|confirmed|reveals?|revealed)"
    r"|it is (?:well|widely|generally) (?:known|accepted|established|recogni[sz]ed)|is (?:widely|generally) (?:considered|regarded|accepted))\b", re.I)
OWN_WORK = re.compile(
    r"\b(?:we|our|i|my|this (?:study|thesis|dissertation|chapter|paper|section|research)|the (?:present|current) study|"
    r"participants|respondents|interviewees|hypothes[ie]s|(?:table|figure|fig\.|chapter|section|appendix) \w+)\b", re.I)


@dataclass
class Reference:
    id: str
    text: str
    number: int | None = None
    doi: str | None = None
    year: str = ""
    cited: int = 0
    misdated: bool = False  # cited, but with a different year

    @property
    def author(self) -> str:
        """The part of the entry that names its authors, for matching."""
        return re.split(r"\(?\b(?:1[89]|20)\d{2}|\(?n\.d\.", NUMBERED.sub("", self.text))[0][:300]


@dataclass
class Citation:
    start: int
    end: int
    label: str
    reference_ids: list[str] = field(default_factory=list)
    problem: str | None = None


@dataclass
class Sentence:
    text: str
    plain: str  # without its citations, for checking
    place: str
    reference_ids: list[str]


@dataclass
class Links:
    style: str  # numbered | author-year | none
    references: list[Reference]
    sentences: list[Sentence]
    unlinked: list[tuple[str, str, str]]  # (citation, what is wrong, place)
    uncited: list[tuple[str, str]]  # (sentence, place)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode() or text
    return re.sub(r"[^a-z0-9]+", " ", plain.lower().replace("'", "")).strip()


def parse_references(entries: list[str]) -> list[Reference]:
    references = []
    for position, entry in enumerate(entries, start=1):
        match = NUMBERED.match(entry)
        body = NUMBERED.sub("", entry)
        # A year in brackets is the publication year; otherwise skip DOIs and page ranges.
        years = re.search(rf"\(\s*({_YEAR})", body) or YEAR.search(re.sub(r"https?://\S+|10\.\d{4,9}/\S+", " ", body))
        year = (years.group(1) if years and years.re.groups else years.group(0) if years else "").lower()
        number = int(match.group(1) or match.group(2)) if match else position
        references.append(Reference(f"r{position}", " ".join(entry.split()), number, clean_doi(entry), year))
    return references


def _names_match(name: str, reference: Reference) -> bool:
    author, wanted = _fold(reference.author), _fold(name)
    if not wanted:
        return False
    if author == wanted or author.startswith(wanted + " "):
        return True
    first = _fold(re.split(r",|\sand\s|&", reference.author)[0])
    if first.endswith(" " + wanted) and len(first.split()) <= 4:  # "van der Berg" cited as "Berg", or "J. Smith"
        return True
    capitals = "".join(word[0] for word in re.findall(rf"\b[{_UPPER}][\w'’-]*", reference.author.split(".")[0]))
    return name.isupper() and len(name) > 1 and capitals.startswith(name)  # WHO


def _find(name: str, year: str, others: str, references: list[Reference]) -> tuple[Reference | None, str | None]:
    """The entry for an author and year, or what is wrong."""
    named = [reference for reference in references if _names_match(name, reference)]
    if not named:
        return None, "This citation has no entry in your reference list."
    year = year.lower()
    matching = [r for r in named if r.year == year] or [r for r in named if r.year[:4] == year[:4] and (len(year) == 4 or len(r.year) == 4)]
    if not matching:
        for reference in named:
            reference.misdated = True
        listed = ", ".join(sorted({r.year for r in named if r.year})) or "no year"
        return None, f"The year does not match your reference list, which has {name} with {listed}."
    seconds = [word for word in _fold(re.sub(r"\bet al\b|\band\b|&|colleagues", " ", others)).split() if len(word) > 1]
    closest = [r for r in matching if all(word in _fold(r.author).split() for word in seconds)]
    return (closest or matching)[0], None


def _author_year(text: str, references: list[Reference]) -> list[Citation]:
    found = []
    for match in PARENTHESES.finditer(text):
        inside, name, others = match.group(1), "", ""
        ids: list[str] = []
        problems, recognised, spans_name, unsure = [], False, False, False
        for index, part in enumerate(inside.split(";")):
            years = PART_YEARS.findall(part)
            lead = PART_NAME.match(part)
            if lead and lead.start(1) < (part.find(years[0]) if years else len(part)):
                name = lead.group(1)
                others = part[lead.end(1):part.find(years[0])] if years else ""
                explicit = bool(re.search(r",|et\s+al|&|\band\b", part[lead.end(1):])) and name.lower() not in MONTHS
            elif index == 0 and (before := NARRATIVE.search(text, max(0, match.start() - 160), match.start())):
                name, others = before.group(1), before.group(2)
                explicit, spans_name = name.split()[-1].lower() not in MONTHS, True
                unsure = "et al" not in others and not problems
            elif not name:
                continue
            else:
                explicit = recognised
            for year in years:
                reference, problem = _find(name, year, others, references)
                if reference:
                    ids.append(reference.id)
                    recognised = True
                # Ordinary brackets such as "(March 2020)" are not citations.
                elif explicit and references:
                    recognised = True
                    if unsure and "no entry" in problem:  # it could be an event, such as "Brexit (2016)"
                        problem = "If this is a citation, it has no entry in your reference list."
                    problems.append((f"{name}{' et al.' if 'et al' in others else ''}, {year}", problem))
                elif explicit:
                    recognised = True
        if recognised:
            label = f"{name} {match.group(0)}" if spans_name else match.group(0)
            found.append(Citation(match.start(), match.end(), label, list(dict.fromkeys(ids))))
            found.extend(Citation(match.start(), match.end(), label, [], problem) for label, problem in problems)
    return found


def _numbers(group: str) -> list[int]:
    numbers: list[int] = []
    for part in re.split(r"[,;]", group.strip("[] ")):
        ends = [int(value) for value in re.findall(r"\d+", part)]
        numbers.extend(range(ends[0], ends[-1] + 1) if len(ends) == 2 and 0 < ends[-1] - ends[0] < 50 else ends)
    return numbers


def _numeric(text: str, references: list[Reference]) -> list[Citation]:
    by_number = {reference.number: reference.id for reference in references}
    found = []
    for match in NUMERIC.finditer(text):
        numbers = _numbers(match.group(0))
        if 0 in numbers:  # an interval such as [0, 1]
            continue
        found.append(Citation(match.start(), match.end(), match.group(0), [by_number[n] for n in numbers if n in by_number]))
        found.extend(
            Citation(match.start(), match.end(), f"[{n}]", [], "This number has no entry in your reference list.")
            for n in numbers if references and n not in by_number
        )
    return found


def _needs_citation(sentence: str) -> bool:
    return len(sentence.split()) >= 6 and not OWN_WORK.search(sentence) and bool(
        STATISTIC.search(sentence) or ASSERTS_RESEARCH.search(sentence))


def link(draft: Draft) -> Links:
    references = parse_references(draft.entries)
    numeric, named = _numeric(draft.text, references), _author_year(draft.text, references)
    citations = numeric if len(numeric) > len(named) else named
    style = "none" if not citations else "numbered" if citations is numeric else "author-year"
    by_id = {reference.id: reference for reference in references}
    sentences, uncited, previous_cited = [], [], False
    for start, end in sentence_spans(draft.text, NUMERIC_MARKER):
        inside = [c for c in citations if start <= c.start < end]
        text = " ".join(draft.text[start:end].split())
        ids = list(dict.fromkeys(i for c in inside for i in c.reference_ids))
        for reference_id in ids:
            by_id[reference_id].cited += 1
        if ids:
            plain, position = "", start
            for a, b in dict.fromkeys((c.start, c.end) for c in inside):
                plain += draft.text[position:a]
                position = b
            plain = re.sub(r"\s+([.,;:])", r"\1", " ".join((plain + draft.text[position:end]).split()))
            if len(re.findall(r"[^\W\d_]{2,}", plain)) >= 4:  # not just "See" before a citation
                sentences.append(Sentence(text, plain, draft.place(start), ids))
        elif not inside and not previous_cited and _needs_citation(text):
            uncited.append((text, draft.place(start)))
        previous_cited = bool(inside)
    unlinked = list(dict.fromkeys((c.label, c.problem, draft.place(c.start)) for c in citations if c.problem))
    return Links(style, references, sentences, unlinked, uncited)

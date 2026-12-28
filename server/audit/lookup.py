"""Finding the text behind each entry in a draft's reference list.

Uploaded papers are matched first. Only the reference list is sent to the
scholarly databases, never the draft itself.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial

from ..models import Record
from ..retrieval.deadline import gather_within
from ..retrieval.passages import letters
from ..retrieval.scholar import europe_pmc_articles, openalex_works
from .citations import Reference
from .draft import NUMBERED

logger = logging.getLogger(__name__)
LOOKUP_SECONDS = 45
DOIS_PER_REQUEST = 40
FRONT_CHARS = 3_000  # the part of a paper that shows its own title and authors
MIN_SHARED_WORDS = 5
# Publishers add these to the title of a paper after withdrawing it, so reference lists do not have them.
RETRACTION_LABEL = re.compile(r"^\W*(?:retracted|withdrawn)(?:\s+(?:article|paper))?\s*[:\]).–—-]+\s*", re.I)

FOUND = "found"
NOT_FOUND = "not_found"
FAILED = "failed"


@dataclass
class Lookup:
    status: str
    record: Record | None = None
    note: str = ""


def guess_title(entry: str) -> str:
    """The title inside a formatted reference, in the common styles."""
    text = re.sub(r"https?://\S+|\bdoi:?\s*\S+|\b10\.\d{4,9}/\S+", "", NUMBERED.sub("", entry), flags=re.I).strip()
    if quoted := re.search(r"[\"“‘']([^\"”]{15,}?)[,.?!]?[\"”’'](?=[\s,.]|$)", text):
        return quoted.group(1)
    dated = re.search(r"\(?\b(?:1[89]|20)\d{2}[a-z]?\b[^)\s]{0,3}\)?[.,:]?\s+", text)
    if dated and dated.start() < len(text) * .6 and dated.end() < len(text) - 15:
        text = text[dated.end():]
    for part in re.split(r"(?<=[^\s.][^\s.])[.?!]\s+|(?<=\b[A-Z])\.\s+(?=[A-Z][a-z]+ [a-z])", text):
        words = part.split()
        initials = sum(bool(re.fullmatch(r"(?:[A-Z]{1,3}[.,]*)+|&", word)) for word in words)
        if len(words) >= 3 and initials / len(words) < .25:
            return part.strip(" .")
    return ""


def is_same_work(record: Record, reference: Reference) -> bool:
    """Whether the reference contains this record's title. Punctuation and case are ignored."""
    full = RETRACTION_LABEL.sub("", record.title)
    title, entry = letters(full)[0], letters(reference.text)[0]
    if len(title) < 12:
        return False
    if title in entry:
        return len(title) >= 30 or not record.year or reference.year[:4] == str(record.year)
    # Reference lists often leave out a subtitle.
    main = letters(re.split(r"[:?–—]", full)[0])[0]
    return len(main) >= 25 and main in entry


def _shared_words(entry: list[str], front: list[str]) -> int:
    """Length of the longest run of consecutive words the two have in common."""
    best, previous = 0, [0] * (len(front) + 1)
    for word in entry:
        current = [0] * (len(front) + 1)
        for index, other in enumerate(front, start=1):
            if word == other:
                current[index] = previous[index - 1] + 1
                best = max(best, current[index])
        previous = current
    return best


def match_uploads(references: list[Reference], uploads: list[Record], chosen: dict[str, str]) -> dict[str, Record]:
    """Pair uploaded papers with references. `chosen` holds pairs the user set, as {reference id: document id}."""
    by_document = {upload.key: upload for upload in uploads}
    pairs = {ref: by_document[doc] for ref, doc in chosen.items() if doc in by_document}
    taken = {record.key for record in pairs.values()}
    options = []
    for upload in uploads:
        if upload.key in taken:
            continue
        front = f"{upload.title} {upload.text[:FRONT_CHARS]}"
        words, squeezed = re.findall(r"\w+", front.lower()), letters(front)[0]
        for reference in references:
            if reference.id in pairs:
                continue
            surname = letters(re.split(r"[,\s]", reference.author.strip())[0])[0]
            if reference.doi and reference.doi in front.lower():
                options.append((1_000, reference.id, upload))
            elif surname and surname in squeezed:
                shared = _shared_words(re.findall(r"\w+", reference.text.lower()), words)
                if shared >= MIN_SHARED_WORDS:
                    options.append((shared, reference.id, upload))
    for _, reference_id, upload in sorted(options, key=lambda option: -option[0]):
        if reference_id not in pairs and upload.key not in taken:
            pairs[reference_id] = upload
            taken.add(upload.key)
    return pairs


def _attempt(search: Callable[[], list[Record | None]]) -> list[Record] | None:
    try:
        return [record for record in search() if record]
    except Exception as exc:
        logger.warning("Reference lookup failed: %s", exc)
        return None


def _by_title(reference: Reference, key: str | None) -> Lookup:
    title = guess_title(reference.text)
    if len(letters(title)[0]) < 12:
        return Lookup(NOT_FOUND, note="No title could be read from this entry.")
    terms = " ".join(re.findall(r"[\w'-]+", title))
    searches = (
        partial(openalex_works, {"filter": f"title.search:{terms}"}, 5, key, need_abstract=False),
        partial(europe_pmc_articles, f'TITLE:"{terms}"', 5, need_abstract=False),
    )
    failed, match = 0, None
    for search in searches:
        records = _attempt(search)
        if records is None:
            failed += 1
            continue
        same = [record for record in records if is_same_work(record, reference)]
        # Prefer the copy with an abstract, and a published version over a preprint.
        same.sort(key=lambda record: (not record.retracted, not record.passages, record.preprint))
        if same and (match is None or (not match.passages and same[0].passages)):
            match = same[0]
        if match and match.passages:
            break
    if match:
        return Lookup(FOUND, match)
    return Lookup(FAILED if failed else NOT_FOUND)


async def look_up(references: list[Reference], openalex_key: str | None) -> dict[str, Lookup]:
    """Search for each reference by DOI, then by title."""
    results: dict[str, Lookup] = {}
    notes: dict[str, str] = {}
    # A comma or a bar would be read as part of the filter.
    dois = list(dict.fromkeys(r.doi for r in references if r.doi and not re.search(r"[,|]", r.doi)))
    groups = [dois[i:i + DOIS_PER_REQUEST] for i in range(0, len(dois), DOIS_PER_REQUEST)]
    found = await gather_within(LOOKUP_SECONDS / 2, [
        partial(_attempt, partial(openalex_works, {"filter": f"doi:{'|'.join(group)}"}, len(group), openalex_key, need_abstract=False))
        for group in groups
    ])
    by_doi = {record.doi: record for records in found for record in records or []}
    for reference in references:
        if record := by_doi.get(reference.doi or ""):
            if is_same_work(record, reference):
                results[reference.id] = Lookup(FOUND, replace(record))
            else:
                notes[reference.id] = f"The DOI in this entry belongs to a different work: “{record.title}”."
    rest = [reference for reference in references if reference.id not in results]
    lookups = await gather_within(LOOKUP_SECONDS, [partial(_by_title, reference, openalex_key) for reference in rest])
    for reference, lookup in zip(rest, lookups):
        lookup = lookup or Lookup(FAILED)
        lookup.note = notes.get(reference.id) or lookup.note
        results[reference.id] = lookup
    return results

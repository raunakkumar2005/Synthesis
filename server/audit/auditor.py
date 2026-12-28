"""Draft auditor: does each citation in the user's own writing say what they claim?"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from ..agents.verifier import verify
from ..llm.client import LLMClient
from ..models import Passage, Record
from ..reports.claims import NOT_CHECKED, NOT_FOUND, PARTIAL, Claim, summarise
from ..retrieval.fulltext import add_full_texts
from .citations import Links, link
from .draft import Draft, read_draft
from .lookup import FAILED, FOUND, Lookup, look_up, match_uploads

MAX_CHECKED = 60  # distinct claims per pass; running it again continues with the rest
NO_TEXT = "None of the papers cited here could be read. Upload one to check this sentence."
ABSTRACT_SILENT = "The abstract doesn't mention this, and only the abstract could be read. Upload the full paper to check it."

ABSTRACT_ONLY = " Only the abstract could be read, so the full paper may say more."


@dataclass
class DraftClaim(Claim):
    plain: str = ""  # the sentence without its citations

    @property
    def statement(self) -> str:
        return self.plain


def open_draft(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    """(what the user sees before checking, what is kept for checking). Blocking."""
    draft = read_draft(data)
    links = link(draft)
    result = {
        "words": len(re.findall(r"\w+", draft.text)), "style": links.style, "claims": [],
        "references": [_reference(reference, None) for reference in links.references],
        "issues": _issues(links, {}), "uncited": [{"text": text, "place": place} for text, place in links.uncited],
        "citedSentences": len(links.sentences), "checked": False,
    }
    return result, {"text": draft.text, "entries": draft.entries, "marks": draft.marks}


def _reference(reference: Any, lookup: Lookup | None) -> dict[str, Any]:
    record = lookup.record if lookup else None
    if lookup is None:
        status = "pending"
    elif record:
        status = "uploaded" if record.key else record.access  # full_text | abstract | none
    else:
        status = lookup.status  # not_found | failed
    return {
        "id": reference.id, "number": reference.number, "text": reference.text, "cited": reference.cited, "status": status,
        "note": lookup.note if lookup else "", "document": record.key or None if record else None,
        "source": {
            name: getattr(record, name) for name in ("title", "url", "year", "doi", "retracted", "pdf_url", "document_id")
        } if record else None,
    }


def _issues(links: Links, lookups: dict[str, Lookup]) -> list[dict[str, str]]:
    """Problems with the citations themselves, most serious first."""
    issues = []

    def add(kind: str, text: str, detail: str, place: str = "") -> None:
        issues.append({"kind": kind, "text": text, "detail": detail, "place": place})

    for reference in links.references:
        lookup = lookups.get(reference.id)
        if lookup and lookup.record and lookup.record.retracted:
            add("retracted", reference.text, "This paper has been retracted.")
    for reference in links.references:
        lookup = lookups.get(reference.id)
        if lookup and "DOI" in lookup.note:
            add("doi", reference.text, lookup.note)
        elif lookup and lookup.status == "not_found":
            add("not_found", reference.text, "Not found in OpenAlex or Europe PMC. Check that it exists. Books, reports and theses are often not listed.")
    for label, problem, place in links.unlinked:
        add("citation", label, problem, place)
    for reference in links.references:
        if not reference.cited and not reference.misdated and links.style != "none":
            add("unused", reference.text, "Listed, but no citation to it was found in the text.")
    return issues


def _key(claim: dict[str, Any] | DraftClaim, documents: dict[str, str]) -> tuple[Any, ...]:
    """Identifies a claim together with what it was checked against."""
    value = claim if isinstance(claim, dict) else asdict(claim)
    return value["text"], tuple(documents.get(source_id, "") for source_id in value["source_ids"])


def _evidence(references: list[dict[str, Any]]) -> dict[str, str]:
    return {r["id"]: f"{r['status']}:{r['document'] or (r['source'] or {}).get('url', '')}" for r in references}


async def audit(
    llm: LLMClient, kept: dict[str, Any], previous: dict[str, Any], uploads: list[Record], chosen: dict[str, str],
    openalex_key: str | None, online: bool, report: Callable[[str, dict[str, Any]], None],
) -> dict[str, Any]:
    """Check a draft, calling `report` with partial results along the way."""
    draft = Draft(kept["text"], kept["entries"], [tuple(mark) for mark in kept["marks"]])
    links = link(draft)
    cited = [reference for reference in links.references if reference.cited]
    result = {**previous, "checked": True}

    report("Matching your papers to the reference list", result)
    pairs = match_uploads(links.references, uploads, chosen)
    lookups = {reference_id: Lookup(FOUND, record) for reference_id, record in pairs.items()}
    if online:
        report("Looking up your references", result)
        missing = [reference for reference in links.references if reference.id not in lookups]
        lookups |= await look_up(missing, openalex_key)
        report("Reading open-access papers", result)
        await add_full_texts([lookups[r.id].record for r in cited if r.id in lookups and lookups[r.id].record and not lookups[r.id].record.key])
    else:
        lookups |= {r.id: Lookup("skipped") for r in links.references if r.id not in lookups}

    result["references"] = [_reference(reference, lookups.get(reference.id)) for reference in links.references]
    result["issues"] = _issues(links, lookups)
    library: dict[str, list[Passage]] = {
        reference_id: lookup.record.passages for reference_id, lookup in lookups.items() if lookup.record and lookup.record.passages
    }
    whole = {i for i in library if lookups[i].record.access == "full_text"}
    now, before = _evidence(result["references"]), _evidence(previous.get("references", []))
    earlier = {_key(claim, before): claim for claim in previous.get("claims", []) if claim["verdict"] != NOT_CHECKED}
    claims, pending = [], []
    for sentence in links.sentences:
        claim = DraftClaim(field=sentence.place, text=sentence.text, source_ids=sentence.reference_ids, plain=sentence.plain)
        claims.append(claim)
        if done := earlier.get(_key(claim, now)):
            for name in ("verdict", "reason", "source_id", "quote", "page", "section"):
                setattr(claim, name, done[name])
        elif any(source_id in library for source_id in claim.source_ids):
            pending.append(claim)
        else:
            claim.reason = NO_TEXT

    def update() -> str:
        for claim in pending:
            # An abstract leaves most of a paper out, so its silence proves nothing.
            if claim.verdict == NOT_FOUND and not all(source_id in whole for source_id in claim.source_ids):
                claim.verdict, claim.reason = NOT_CHECKED, ABSTRACT_SILENT
            elif claim.verdict == PARTIAL and claim.source_id not in whole and not claim.reason.endswith(ABSTRACT_ONLY):
                claim.reason += ABSTRACT_ONLY
        result["claims"] = [{name: value for name, value in claim.public().items() if name != "plain"} for claim in claims]
        result["summary"] = summarise(claims)
        return f"Checking claims, {sum(bool(claim.reason or claim.quote) for claim in claims)} of {len(claims)} done"

    report(update(), result)
    async for _ in verify(llm, pending, library, limit=MAX_CHECKED):
        report(update(), result)
    for claim in pending:
        if claim.reason.startswith("Only the first"):
            claim.reason = "Not reached yet. Check again to continue."
    update()
    result["remaining"] = Counter(claim.reason for claim in claims)["Not reached yet. Check again to continue."]
    result["lookupFailed"] = sum(lookup.status == FAILED for lookup in lookups.values())
    return result

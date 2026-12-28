import asyncio
import io

import pytest
from docx import Document

from server.audit import auditor, lookup
from server.audit.citations import link, parse_references
from server.audit.draft import read_draft
from server.audit.lookup import FAILED, NOT_FOUND, Lookup, guess_title, is_same_work, look_up, match_uploads
from server.models import Passage, Record
from server.retrieval.extract import UnreadableDocumentError, docx_passages

from .conftest import FakeLLM, make_pdf

DRAFT = """# Introduction
Sleep loss raises tau in adults (Smith & Jones, 2020; Lee et al., 2019a). Van der Berg (2018) found no effect on amyloid.
According to Lee et al. (2019b), clearance falls by 30%. The trial ran late (March 2020). See the review (Brown, 2015, p. 4).
# Results
About 45% of all adults sleep badly at night. We found that 20% of people dropped out.
The policy is widespread (WHO, 2021). Garcia (2017) disagrees. Wright et al. (2003) agree.
# References
Smith, J., & Jones, K. (2020). Sleep deprivation raises tau in adults. Brain, 12(3), 1-9. https://doi.org/10.1000/abc.
Lee, A., Roy, B., & Diaz, C. (2019a). Naps and memory in older people. Sleep, 4, 5.
Lee, A., & Kim, D. (2019b). Clearance of tau at night. Sleep, 5, 6.
van der Berg, J. (2018). Amyloid and sleep. Neuron.
Brown, C. (2016). A review of sleep. Lancet.
World Health Organization. (2021). Global sleep policy report. WHO Press.
Unused, X. (2001). Nobody cites this work here. Nature.
"""


def links(text):
    return link(read_draft(text.encode()))


def test_author_year_citations_are_linked():
    found = links(DRAFT)
    assert found.style == "author-year"
    assert [(s.place, s.reference_ids) for s in found.sentences] == [
        ("Introduction", ["r1", "r2"]), ("Introduction", ["r4"]), ("Introduction", ["r3"]), ("Results", ["r6"])]
    assert found.sentences[0].plain == "Sleep loss raises tau in adults."
    assert found.sentences[2].plain == "According to Lee et al., clearance falls by 30%."
    problems = {label: problem for label, problem, _ in found.unlinked}
    assert set(problems) == {"Brown, 2015", "Garcia, 2017", "Wright et al., 2003"}
    assert "2016" in problems["Brown, 2015"] and problems["Garcia, 2017"].startswith("If this is a citation")
    # The student's own result needs no citation; the general statistic does.
    assert [text for text, _ in found.uncited] == ["About 45% of all adults sleep badly at night."]
    issues = auditor._issues(found, {})
    assert [i["text"][:6] for i in issues if i["kind"] == "unused"] == ["Unused"]  # not Brown, which is only misdated


def test_numbered_citations_are_linked():
    found = links(
        "Sleep loss raises tau [1,3–4]. It also harms memory.[2] Nothing else is known [9]. Values in [0, 1] matter.\n"
        "References\n1. Lee A, Roy B. Tau in adults. Brain. 2020;1:2.\n2. Kim D. Memory and sleep loss\nin older adults. Sleep. 2019;1995-2003.\n"
        "3. Roy B. Third thing here. J X. 2001.\n4. Diaz C. Fourth thing here. J Y. 2002.\n")
    assert found.style == "numbered" and [s.reference_ids for s in found.sentences] == [["r1", "r3", "r4"], ["r2"]]
    assert [label for label, *_ in found.unlinked] == ["[9]"]
    assert "in older adults" in found.references[1].text and found.references[1].year == "2019"


def test_pdf_draft_joins_pages_and_drops_running_heads():
    pages = [
        f"My Thesis\n{first}\n{number}" for number, first in enumerate([
            "Sleep loss was found to raise the level of tau in healthy adults and\nthe effect was largest in the group that slept",
            "least of all (Smith, 2020). A second sentence follows here and is long.\nMore of the text on this page goes on for a while.",
            "References\nSmith, J. (2020). Sleep deprivation raises tau in\nadults. Brain, 1.\nLee, A. (2019). Naps and memory. Sleep.",
        ], start=1)]
    draft = read_draft(make_pdf(pages))
    found = link(draft)
    assert "My Thesis" not in draft.text and len(draft.entries) == 2
    [sentence] = found.sentences
    assert sentence.text.startswith("Sleep loss was") and "slept least of all" in sentence.text and sentence.place == "Page 1"


def word_file():
    document = Document()
    document.add_heading("Background", 1)
    paragraph = document.add_paragraph("Sleep loss raises tau in adults.")
    paragraph.add_run("1,2").font.superscript = True
    area = document.add_paragraph("The plot covered 40 cm")
    area.add_run("2").font.superscript = True
    area.add_run(" of ground in total.")
    document.add_heading("References", 1)
    document.add_paragraph("Smith J. Sleep deprivation raises tau in adults. Brain. 2020;1:2.")
    document.add_paragraph("Lee A. Naps and memory in older people. Sleep. 2019;4:5.")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def test_word_draft_with_superscript_numbers():
    draft = read_draft(word_file())
    assert "adults.[1,2]" in draft.text and "40 cm2 of ground" in draft.text
    [sentence] = link(draft).sentences
    assert sentence.reference_ids == ["r1", "r2"] and sentence.place == "Background"
    assert [p.section for p in docx_passages(word_file())] == ["Background"]


@pytest.mark.parametrize("data", [b"PK\x03\x04 word/ broken", b"\x00\x01\x02", b"   "])
def test_unreadable_drafts_are_explained(data):
    with pytest.raises(UnreadableDocumentError):
        read_draft(data)


@pytest.mark.parametrize("entry, title", [
    ("Holth, J. K., & Wang, C. (2019). The sleep-wake cycle regulates tau. Science, 363, 880.", "The sleep-wake cycle regulates tau"),
    ("2. Lucey BP, McCullough A. Reduced sleep is associated with tau pathology. Sci Transl Med. 2019;11.", "Reduced sleep is associated with tau pathology"),
    ("[6] R. Roediger and J. Karpicke, “Test-enhanced learning: A long title,” Psychol. Sci., 2006.", "Test-enhanced learning: A long title"),
    ("Kahneman, D. (2011). Thinking, fast and slow. Farrar, Straus and Giroux.", "Thinking, fast and slow"),
])
def test_titles_are_read_from_common_styles(entry, title):
    assert guess_title(entry) == title


def paper(title, **details):
    return Record(**{"url": "https://doi.org/10.1/x", "source_type": "scholarly", "access": "abstract", "passages": [Passage("Abstract text.")], "title": title} | details)


def test_a_different_paper_is_not_accepted_as_the_reference():
    [reference] = parse_references(["Smith, J. (2020). Sleep deprivation raises tau in adults. Brain."])
    assert is_same_work(paper("Sleep Deprivation Raises Tau in Adults."), reference)
    assert is_same_work(paper("Sleep deprivation raises tau in adults: a crossover trial"), reference)
    assert not is_same_work(paper("Sleep deprivation raises tau in mice"), reference)
    assert not is_same_work(paper("Sleep"), reference)


def test_uploads_are_matched_by_front_matter_and_user_choice():
    references = parse_references([
        "Smith, J. (2020). Sleep deprivation raises tau in adults. Brain.", "Lee, A. (2019). Naps and memory in older people. Sleep.",
        "Roy, B. (2001). Something else altogether here. Nature."])
    uploads = [
        paper("download(3).pdf", key="d1", passages=[Passage("Sleep deprivation raises tau in adults\nJane Smith, Brain Lab")]),
        paper("x.pdf", key="d2", passages=[Passage("Unrelated front page")]),
        # Cites Lee's paper later on, but is not that paper.
        paper("y.pdf", key="d3", passages=[Passage("z " * 2_000 + "Lee naps and memory in older people")]),
    ]
    assert {k: v.key for k, v in match_uploads(references, uploads, {}).items()} == {"r1": "d1"}
    assert {k: v.key for k, v in match_uploads(references, uploads, {"r3": "d2"}).items()} == {"r1": "d1", "r3": "d2"}


def test_look_up_reports_wrong_dois_missing_works_and_outages(monkeypatch):
    references = parse_references([
        "Smith, J. (2020). Sleep deprivation raises tau in adults. Brain. https://doi.org/10.1000/right",
        "Kim, D. (2015). Learning to garden in cities at night. Plants. https://doi.org/10.1000/wrong"])
    monkeypatch.setattr(lookup, "openalex_works", lambda query, *a, **k: [
        paper("Sleep deprivation raises tau in adults", doi="10.1000/right"), paper("Another work", doi="10.1000/wrong")] if "doi:" in query["filter"] else [])
    monkeypatch.setattr(lookup, "europe_pmc_articles", lambda *a, **k: [])
    found = asyncio.run(look_up(references, None))
    assert found["r1"].record and found["r2"].status == NOT_FOUND and "Another work" in found["r2"].note

    def broken(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(lookup, "openalex_works", broken)
    monkeypatch.setattr(lookup, "europe_pmc_articles", broken)
    assert {item.status for item in asyncio.run(look_up(references, None)).values()} == {FAILED}


@pytest.mark.parametrize("label", ["RETRACTED ARTICLE: ", "Retracted: ", "[Retracted] ", "WITHDRAWN: ", ""])
def test_a_retraction_label_in_the_title_does_not_hide_the_paper(label):
    [reference] = parse_references(["Lesné, S. (2006). A specific amyloid-β protein assembly in the brain impairs memory. Nature, 440, 352-357."])
    assert is_same_work(paper(f"{label}A specific amyloid-β protein assembly in the brain impairs memory"), reference)
    assert not is_same_work(paper(f"{label}Withdrawn soldiers and memory in later life"), reference)


def test_audit_never_treats_silence_in_an_abstract_as_an_error(monkeypatch):
    text = (
        "Sleep loss raises tau (Smith, 2020). Naps restore memory fully (Lee, 2019). Tau doubles in mice (Roy, 2001).\nReferences\n"
        "Smith, J. (2020). Sleep deprivation raises tau in adults. Brain.\nLee, A. (2019). Naps and memory in older people. Sleep.\n"
        "Roy, B. (2001). Something else altogether here. Nature.\n")
    records = {
        "r1": paper("Sleep deprivation raises tau in adults", retracted=True, passages=[Passage("Sleep loss raised tau in all of the adults.")]),
        "r2": paper("Naps and memory in older people", passages=[Passage("Naps and memory were studied in older people.")])}

    async def find(references, key):
        return {r.id: Lookup("found", records[r.id]) if r.id in records else Lookup(NOT_FOUND) for r in references}

    async def nothing(papers):
        assert "mice" not in str(papers)

    monkeypatch.setattr(auditor, "look_up", find)
    monkeypatch.setattr(auditor, "add_full_texts", nothing)
    result, kept = auditor.open_draft(text.encode())
    llm = FakeLLM(verifier={"results": [
        {"claim": "c1", "verdict": "supported", "quote": "Sleep loss raised tau in all of the adults.", "reason": "Stated."},
        {"claim": "c2", "verdict": "not_found", "quote": "", "reason": "Nothing on it."}]})

    def check(previous):
        return asyncio.run(auditor.audit(llm, kept, previous, [], {}, None, True, lambda *a: None))

    result = check(result)
    assert [claim["verdict"] for claim in result["claims"]] == ["supported", "not_checked", "not_checked"]
    assert result["claims"][1]["reason"] == auditor.ABSTRACT_SILENT and result["claims"][2]["reason"] == auditor.NO_TEXT
    assert [issue["kind"] for issue in result["issues"]] == ["retracted", "not_found"]
    # Checking again keeps settled verdicts and asks only about the rest.
    llm.prompts.clear()
    result = check(result)
    assert result["claims"][0]["verdict"] == "supported" and "Sleep loss raises tau" not in llm.prompts["verifier"].split("CLAIMS")[-1]

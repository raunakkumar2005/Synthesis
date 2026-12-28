import asyncio

import pytest

from server.agents.verifier import MAX_CLAIMS, missing_numbers, verify
from server.models import Passage
from server.reports.claims import Claim, count_uncited, extract_claims, split_sentences, summarise

from .conftest import FakeLLM

SENTENCE = "Total tau rose by 51.5% after one night of sleep deprivation in adults."
LIBRARY = {"s1": [Passage("Background on sleep."), Passage(SENTENCE, page=3)], "s2": [Passage("Bananas contain potassium.")]}


def check(claim, **result):
    llm = FakeLLM(verifier={"results": [{"claim": "c1", "reason": "r", **result}]})

    async def drain():
        return [provider async for provider in verify(llm, [claim], LIBRARY)]

    asyncio.run(drain())
    return claim


def claim(text="Tau rose by 51.5% after sleep deprivation [s1].", ids=("s1",)):
    return Claim("abstract", text, list(ids))


def test_sentences_keep_their_citations():
    assert split_sentences("Smith et al. found a rise [s1]. It fell (e.g. in mice). [s2] So what? Yes.\n\nNew 0.5 mg dose [s3]") == [
        "Smith et al. found a rise [s1].", "It fell (e.g. in mice). [s2]", "So what?", "Yes.", "New 0.5 mg dose [s3]",
    ]
    assert split_sentences("") == []


def test_claims_come_from_cited_sentences_with_findings_first():
    report = {"abstract": "A [s1]. No source.", "sections": [{"heading": "H", "body": "Uncited one. B [s2, s1]."}]}
    assert [(c.field, c.text, c.source_ids) for c in extract_claims(report)] == [
        ("sections.0", "B [s2, s1].", ["s2", "s1"]), ("abstract", "A [s1].", ["s1"]),
    ]
    assert count_uncited(report) == 1
    assert claim().statement == "Tau rose by 51.5% after sleep deprivation."


def test_supported_verdict_records_the_real_quote_and_page():
    result = check(claim(), verdict="supported", quote=SENTENCE.upper())
    assert (result.verdict, result.quote, result.page, result.source_id) == ("supported", SENTENCE[:-1], 3, "s1")


@pytest.mark.parametrize("verdict", ["supported", "partial", "contradicted"])
def test_verdict_with_invented_quote_is_discarded(verdict):
    result = check(claim(), verdict=verdict, quote="Tau definitely increased in every single participant studied.")
    assert result.verdict == "not_checked" and result.quote is None


def test_quote_must_come_from_a_cited_source():
    result = check(claim(ids=("s2",), text="Bananas contain tau [s2]."), verdict="supported", quote=SENTENCE)
    assert result.verdict == "not_checked"


def test_wrong_figure_downgrades_supported():
    result = check(claim("Tau rose by 80% after sleep deprivation [s1]."), verdict="supported", quote=SENTENCE)
    assert result.verdict == "partial" and "80" in result.reason


def test_missing_numbers_ignores_names_and_number_words():
    passages = [Passage("In 1,200 adults, two doses of P-tau181 and Aβ42.")]
    assert missing_numbers("P-tau181 in 1200 adults after 2 doses, 3 weeks", passages) == ["3"]


def test_unrelated_source_needs_no_model():
    llm_free = check(claim("Glymphatic clearance fell [s2].", ids=("s2",)), verdict="supported", quote="x")
    assert llm_free.verdict == "not_found"


@pytest.mark.parametrize("reply", [None, "garbage", {"results": None}, {"results": [{"claim": "c1", "verdict": "maybe"}]}])
def test_unusable_replies_leave_claims_unchecked(reply):
    claims = [claim()]

    async def drain():
        async for _ in verify(FakeLLM(verifier=reply), claims, LIBRARY):
            pass

    asyncio.run(drain())
    assert claims[0].verdict == "not_checked" and claims[0].reason


def test_repeats_share_one_check_and_excess_is_reported():
    claims = [claim(), claim("Tau rose by 51.5% after sleep deprivation. [s1]")]
    claims += [claim(f"Tau rose after sleep deprivation in cohort {n} [s1].") for n in range(MAX_CLAIMS + 5)]
    llm = FakeLLM(verifier={"results": [{"claim": "c1", "verdict": "supported", "quote": SENTENCE, "reason": ""}]})

    async def drain():
        return [p async for p in verify(llm, claims, LIBRARY)]

    assert len(asyncio.run(drain())) == 5
    assert claims[0].verdict == claims[1].verdict == "supported"
    assert "Only the first" in claims[-1].reason
    assert summarise(claims)["total"] == len(claims)

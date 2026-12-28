import asyncio

import pytest

from server.agents.critic import apply_evaluations, critique
from server.agents.planner import plan
from server.agents.writer import clean_report
from server.llm.parsing import parse_json_object

from .conftest import FakeLLM


def test_unreachable_critic_never_marks_sources_supported(sources):
    asyncio.run(critique(FakeLLM(), "q", sources))
    assert {s.critic_verdict for s in sources} == {"not_assessed"}
    assert all(s.usable for s in sources)


class SequenceLLM(FakeLLM):
    """Gives the next critic answer on each call."""

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.asked = list(answers), []

    async def complete(self, prompt, stage):
        self.asked.append(prompt)
        self.responses[stage] = self.answers.pop(0)
        return await super().complete(prompt, stage)


def judged(*ids):
    return {"evaluations": [{"source_id": i, "verdict": "supported"} for i in ids], "overall_reason": "Fine."}


@pytest.mark.parametrize("first,asked_again", [(None, 3), ({"evaluations": []}, 3), (judged("s2"), 2)])
def test_unassessed_sources_are_asked_about_once_more(sources, first, asked_again):
    llm = SequenceLLM(first, judged("s1", "s2", "s3"))
    review = asyncio.run(critique(llm, "q", sources))
    assert {s.critic_verdict for s in sources} == {"supported"} and review.overall_reason == "Fine."
    assert len(llm.asked) == 2 and llm.asked[1].count("excerpt=") == asked_again


def test_partial_and_malformed_critic_output(sources):
    assessed = apply_evaluations(sources, [
        {"source_id": "[S1]", "verdict": "Supported"},
        {"source_id": "s2", "verdict": "probably fine"},
        "junk",
    ])
    assert assessed == 1
    assert [s.critic_verdict for s in sources] == ["supported", "not_assessed", "not_assessed"]


def test_rejected_sources_are_not_usable(sources):
    apply_evaluations(sources, [{"source_id": "s1", "verdict": "contradicted"}, {"source_id": "s2", "verdict": "unverified"}])
    assert [s.usable for s in sources] == [False, False, True]
    sources[2].retracted = True
    assert not sources[2].usable


@pytest.mark.parametrize("raw", [None, "nope", {}, {"evaluations": None}])
def test_critic_tolerates_missing_evaluations(sources, raw):
    assert apply_evaluations(sources, raw) == 0


def test_writer_flags_invented_citations():
    report, check = clean_report({
        "abstract": "Known [s1, s99]. Invented [s42].",
        "sections": [{"heading": "H", "body": "Text [s2].", "citation": "s77"}],
        "discussion": ["one", "two"],
    }, {"s1", "s2"})
    assert report["abstract"] == "Known [s1]. Invented [citation needed]."
    assert report["sections"][0]["citation"] == "s2"
    assert report["discussion"] == "one\n\ntwo"
    assert check.total == 4 and check.invalid_ids == ["s99", "s42"]


@pytest.mark.parametrize("sections", [None, [], ["x"], [{"heading": "H", "body": "No source"}]])
def test_writer_rejects_reports_without_cited_sections(sections):
    assert clean_report({"sections": sections}, {"s1"}) is None


def test_planner_falls_back_without_angles():
    result = asyncio.run(plan(FakeLLM(planner="not json"), "q"))
    assert result.angles == [] and result.rationale and result.queries == ["q"]


def test_parse_json_object_handles_fences_and_prose():
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('Sure! {"a": 1} Done.') == {"a": 1}
    assert parse_json_object("[1]") is None

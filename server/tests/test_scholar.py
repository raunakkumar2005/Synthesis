"""Parsing of each database's response format, from trimmed real responses."""
from types import SimpleNamespace

import pytest

from server.retrieval import scholar


def respond(monkeypatch, data=None, content=b""):
    calls = []

    def get(url, params, headers=None):
        calls.append((url, params, headers))
        return SimpleNamespace(json=lambda: data, content=content)

    monkeypatch.setattr(scholar, "_get", get)
    return calls


def test_openalex(monkeypatch):
    calls = respond(monkeypatch, {"results": [
        {
            "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1000/ABC", "title": "Tau &amp; &lt;i&gt;sleep&lt;/i&gt;.",
            "ids": {"pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/7289061"}, "publication_year": 2020, "type": "article",
            "authorships": [{"author": {"display_name": "A. Lee"}}, {"author": {"display_name": None}}],
            "primary_location": {"source": {"display_name": "Brain", "type": "journal"}},
            "best_oa_location": {"pdf_url": "https://x.org/a.pdf"}, "is_retracted": True, "cited_by_count": 7,
            "abstract_inverted_index": {"rose": [1], "Tau": [0], "sharply.": [2]},
        },
        {"id": "https://openalex.org/W2", "title": "No abstract", "primary_location": None, "best_oa_location": None},
    ]})
    paper, missing = scholar.search_openalex("tau (sleep)?", 5, "KEY")
    assert missing is None
    assert (paper.title, paper.text, paper.doi, paper.pmcid) == ("Tau & sleep", "Tau rose sharply.", "10.1000/abc", "PMC7289061")
    assert paper.retracted and not paper.preprint and paper.authors == ["A. Lee"] and paper.venue == "Brain"
    assert "KEY" not in str(calls[0][1]) and "?" not in calls[0][1]["search"]


def test_europe_pmc(monkeypatch):
    respond(monkeypatch, {"resultList": {"result": [
        {"id": "1", "source": "PPR", "title": "T", "abstractText": "<h4>Background</h4>Tau rose.", "pubYear": "2024"},
        {"id": "2", "source": "MED", "title": "U", "abstractText": "x", "pmcid": "PMC9", "pubTypeList": {"pubType": ["Retracted Publication"]}},
    ]}})
    preprint, retracted = scholar.search_europe_pmc("q", 5, None)
    assert preprint.preprint and preprint.text == "Background Tau rose." and preprint.url == "https://europepmc.org/article/PPR/1"
    assert retracted.retracted and retracted.pmcid == "PMC9"


def test_arxiv(monkeypatch):
    calls = respond(monkeypatch, content=b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <id>http://arxiv.org/abs/1706.03762v7</id><published>2017-06-12T00:00:00Z</published>
        <title>Attention Is\n All You Need</title><summary>We propose the Transformer.</summary><author><name>A. Vaswani</name></author>
        </entry></feed>""")
    [paper] = scholar.search_arxiv("the attention transformer", 5, None)
    assert calls[0][1]["search_query"] == "all:attention AND all:transformer"
    assert (paper.title, paper.doi, paper.year) == ("Attention Is All You Need", "10.48550/arxiv.1706.03762", 2017)
    assert paper.pdf_candidates == ["https://arxiv.org/pdf/1706.03762v7"] and paper.preprint


def test_semantic_scholar(monkeypatch):
    respond(monkeypatch, {"data": [{
        "title": "T", "abstract": "A.", "url": "https://s2.org/1", "externalIds": {"ArXiv": "2401.1", "PubMedCentral": "55"},
        "openAccessPdf": None, "authors": [{"name": "B"}], "venue": "",
    }]})
    [paper] = scholar.search_semantic_scholar("q", 5, "k")
    assert (paper.doi, paper.pmcid, paper.preprint, paper.venue) == ("10.48550/arxiv.2401.1", "PMC55", True, None)


@pytest.mark.parametrize("value,expected", [
    ("https://doi.org/10.1126/Science.1241224", "10.1126/science.1241224"), ("doi:10.1/x", None), (None, None), ("n/a", None),
])
def test_clean_doi(value, expected):
    assert scholar.clean_doi(value) == expected

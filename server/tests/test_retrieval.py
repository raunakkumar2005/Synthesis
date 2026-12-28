import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from server import net
from server.config import Settings
from server.models import Passage, Record, ResearchRequest
from server.retrieval import fulltext, gather, scholar, web_search
from server.retrieval.deadline import gather_within
from server.retrieval.extract import UnreadableDocumentError, article_xml_passages, pdf_passages
from server.retrieval.fetch import fetch_url
from server.retrieval.passages import locate_quote
from server.retrieval.reranker import CROSS_ENCODER, LEXICAL, Reranker
from server.retrieval.retriever import Retriever
from server.retrieval.scholar import ScholarSearch
from server.retrieval.web_search import WebSearch

from .conftest import make_pdf


@pytest.fixture
def local_site():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/secret")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write("<script>x</script><p>Tau β levels rose.</p>".encode() * 10)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", hits
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("address,public", [
    ("8.8.8.8", True), ("2606:4700::1111", True), ("127.0.0.1", False), ("10.0.0.1", False),
    ("169.254.169.254", False), ("::1", False), ("::ffff:127.0.0.1", False), ("fe80::1%eth0", False), ("224.0.0.1", False),
])
def test_public_address_check(address, public):
    assert net.is_public_address(address) is public


def test_fetch_refuses_private_hosts_before_sending_a_request(local_site):
    base, hits = local_site
    assert fetch_url(f"{base}/secret") is None
    assert fetch_url(f"{base.replace('127.0.0.1', 'localhost')}/secret") is None
    assert fetch_url("file:///etc/passwd") is None
    assert hits == []


def test_fetch_refuses_redirect_to_private_host(local_site, monkeypatch):
    base, hits = local_site
    answers = iter([True, False])
    monkeypatch.setattr(net, "is_public_address", lambda _: next(answers))
    assert fetch_url(f"{base}/redirect") is None
    assert hits == ["/redirect"]


def test_fetch_extracts_text(local_site, monkeypatch):
    monkeypatch.setattr(net, "is_public_address", lambda _: True)
    page = fetch_url(f"{local_site[0]}/page")
    assert page.text.startswith("Tau β levels rose.") and "script" not in page.text


def record(title, text, kind="web_search", **details):
    return Record(title=title, url=f"https://x.org/{title}", source_type=kind, access="extract", passages=[Passage(text)], **details)


class SpyReranker:
    def __init__(self, scores=None):
        self.scores = scores

    def score(self, query, passages):
        self.query = query
        return (self.scores or [0.9] * len(passages))[: len(passages)], CROSS_ENCODER


def test_ranking_drops_unrelated_and_keeps_submitted():
    records = [
        record("a", "bananas contain potassium"), record("b", "sleep raises tau"),
        record("c", "sleep deprivation raised tau levels"), record("mine", "nothing in common", "submitted_document"),
    ]
    ranked, mode = Retriever(Reranker("unused", enabled=False)).rank("sleep deprivation tau", records)
    assert mode == LEXICAL
    assert [r.title for r, _ in ranked] == ["mine", "c", "b"]
    assert [s.id for s in Retriever.to_sources("tau", ranked)] == ["s1", "s2", "s3"]


def test_reranker_sees_only_the_question_and_can_veto():
    spy = SpyReranker([0.9, 0.01])
    records = [record("a", "glymphatic clearance system"), record("b", "glymphatic")]
    ranked, _ = Retriever(spy).rank("sleep and tau", records, ["glymphatic system clearance"])
    assert spy.query == "sleep and tau"
    assert [r.title for r, _ in ranked] == ["a"]


def test_missing_model_falls_back(tmp_path, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "transformers", None)
    reranker = Reranker(tmp_path)
    assert reranker.mode == "loading"
    assert reranker.score("a tau", ["tau"])[1] == LEXICAL


def test_no_evidence_is_invented_when_nothing_is_found(settings):
    pool = asyncio.run(gather.gather_records(
        ResearchRequest(query="monetary policy"), ["monetary"], [], ScholarSearch(settings), WebSearch(settings), False
    ))
    assert pool.records == [] and pool.providers == []


def test_duplicates_merge_and_prefer_the_published_version():
    title = "Sleep deprivation and tau in healthy adults"
    papers = [
        record(title, "a", "scholarly", doi="10.1/pre", preprint=True, cited_by=2, pdf_candidates=["https://x.org/p.pdf"]),
        record(title.upper() + ".", "b", "scholarly", doi="10.1/pub", cited_by=9, retracted=True),
        record("Other", "c", "scholarly", doi="10.1/pub"),
        record("Editorial", "d"), Record("Editorial", "https://y.org", "web_search", "extract"),
    ]
    merged = gather.deduplicate(papers)
    assert len(merged) == 3
    assert (merged[0].doi, merged[0].preprint, merged[0].cited_by, merged[0].retracted) == ("10.1/pub", False, 9, True)
    assert merged[0].pdf_candidates == ["https://x.org/p.pdf"]


def test_quotes_are_located_despite_pdf_artifacts():
    passages = [Passage("Intro."), Passage("We found that tau in\nthe ﬂuid rose by 51.5% – a “large” effect.", page=4)]
    quote, passage = locate_quote('tau in the fluid rose by 51.5% - a "large" effect', passages)
    assert passage.page == 4 and quote == "tau in\nthe ﬂuid rose by 51.5% – a “large” effect"
    assert locate_quote("tau in the fluid fell by 51.5%, a large effect", passages) is None
    assert locate_quote("tau", passages) is None


def test_pdf_pages_references_and_errors():
    filler = "Sleep loss raised tau in the cerebrospinal fluid of adults. " * 3
    passages = pdf_passages(make_pdf([filler, "Second page finding about clearance.", "Closing text.\nReferences\nSmith 2001 tau"]))
    assert [p.page for p in passages] == [1, 2, 3]
    assert "Smith" not in passages[-1].text
    with pytest.raises(UnreadableDocumentError, match="scan"):
        pdf_passages(make_pdf([""]))
    with pytest.raises(UnreadableDocumentError, match="damaged"):
        pdf_passages(b"%PDF-1.4 broken")


def test_article_xml_keeps_sections_and_refuses_entities():
    xml = b"<article><body><sec><title>Results</title><p>Tau <italic>rose</italic>.</p><sec><p>Nested.</p></sec></sec></body></article>"
    [passage] = article_xml_passages(xml)
    assert (passage.text, passage.section) == ("Tau rose. Nested.", "Results")
    with pytest.raises(Exception, match="Entit"):
        article_xml_passages(b'<!DOCTYPE a [<!ENTITY x "y">]><article><body><p>&x;</p></body></article>')


def test_failed_database_is_reported(monkeypatch):
    def broken(*args):
        raise ConnectionError

    monkeypatch.setattr(scholar, "search_openalex", broken)
    monkeypatch.setattr(scholar, "search_europe_pmc", lambda *args: [record("p", "text", "scholarly"), None])
    monkeypatch.setattr(scholar, "search_arxiv", lambda *args: [])
    papers, answered, failed = asyncio.run(ScholarSearch(Settings()).search(["q"]))
    assert [p.title for p in papers] == ["p"]
    assert answered == ["Europe PMC", "arXiv"] and failed == ["OpenAlex"]


def test_slow_calls_miss_the_deadline_without_blocking():
    def broken():
        raise ValueError

    started = time.monotonic()
    results = asyncio.run(gather_within(0.2, [lambda: "fast", lambda: time.sleep(1.5) or "late", broken]))
    assert results == ["fast", None, None] and time.monotonic() - started < 1


def test_full_text_falls_back_to_abstract(monkeypatch):
    monkeypatch.setattr(fulltext, "fetch_pdf", lambda url: [Passage("cover page")])
    paper = record("p", "abstract", "scholarly", doi="10.48550/arxiv.1.2", pdf_candidates=["https://x.org/p.pdf"])
    paper.access = "abstract"
    asyncio.run(fulltext.add_full_texts([paper]))
    assert paper.access == "abstract" and len(paper.passages) == 1 and paper.pdf_url is None
    tried = []

    def only_second_works(url):
        tried.append(url)
        return [Passage("x" * 4000, page=2)] if "x.org" in url else []

    monkeypatch.setattr(fulltext, "fetch_pdf", only_second_works)
    asyncio.run(fulltext.add_full_texts([paper]))
    assert paper.access == "full_text" and paper.passages[1].page == 2
    assert paper.pdf_url == "https://x.org/p.pdf" and tried == ["https://arxiv.org/pdf/1.2", "https://x.org/p.pdf"]


def test_search_reports_actual_provider_and_does_not_cache_failures(monkeypatch):
    def broken(*args):
        raise ConnectionError

    monkeypatch.setattr(web_search, "_tavily", broken)
    monkeypatch.setattr(web_search, "_exa", broken)
    search = WebSearch(Settings(tavily_key="t", exa_key="e"))
    assert search.search("q") == (None, [])
    search._providers[1] = ("exa", "e", lambda *args: [{"url": "u"}])
    assert search.search("q") == ("exa", [{"url": "u"}])


def test_a_hanging_full_text_service_is_skipped(monkeypatch):
    monkeypatch.setattr(fulltext, "_europe_pmc", fulltext.CircuitBreaker(2, 600))
    asked = []

    def hang(url, timeout):
        asked.append(url)
        raise fulltext.requests.ReadTimeout

    monkeypatch.setattr(fulltext.quick_session, "get", hang)
    monkeypatch.setattr(fulltext, "fetch_pdf", lambda url: [Passage("x" * 4000, page=1)])
    for number in range(5):
        paper = record(f"p{number}", "abstract", "scholarly", pmcid=f"PMC{number}", pdf_candidates=["https://x.org/p.pdf"])
        paper.access = "abstract"
        asyncio.run(fulltext.add_full_texts([paper]))
        assert paper.access == "full_text"  # the PDF is used instead
    assert len(asked) == 2


def test_pdfs_are_tried_while_the_full_text_service_is_slow(monkeypatch):
    monkeypatch.setattr(fulltext, "HEAD_START_SECONDS", .05)
    monkeypatch.setattr(fulltext, "_from_europe_pmc", lambda pmcid: time.sleep(.6) or [Passage("y" * 4000)])
    monkeypatch.setattr(fulltext, "fetch_pdf", lambda url: [Passage("x" * 4000, page=1)] if "good" in url else [])
    good, bad = (record(name, "abstract", "scholarly", pmcid="PMC1", pdf_candidates=[f"https://x.org/{name}.pdf"]) for name in ("good", "bad"))
    started = time.monotonic()
    assert fulltext.find_full_text(good)[1] == "https://x.org/good.pdf" and time.monotonic() - started < .5
    assert fulltext.find_full_text(bad)[0][0].text.startswith("y")  # the slow answer is still used if no PDF works

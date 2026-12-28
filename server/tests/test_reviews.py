import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from server.main import create_app
from server.models import Passage, Record
from server.retrieval import scholar
from server.reviews import checker

from .conftest import FakeLLM
from .test_api import RESPONSES, run, sign_up

OLD, NEW = "Sleep deprivation raised tau by 50% in healthy volunteers.", "Sleep deprivation did not change tau in a larger group of volunteers."


def paper(title, text, doi, **details):
    return Record(title=title, url=f"https://doi.org/{doi}", source_type="scholarly", access="abstract", doi=doi, passages=[Passage(text, section="Abstract")], **details)


class Databases:
    """Scripted scholarly databases; `fail` names those that are down."""

    def __init__(self):
        self.papers = [paper("Sleep deprivation raises tau in volunteers", OLD, "10.1000/old")]
        self.retracted, self.fail, self.since = set(), set(), []

    def search(self, name):
        def find(query, limit, key, since=None):
            self.since.append(since)
            if name in self.fail:
                raise OSError("down")
            return [paper(p.title, p.text, p.doi) for p in self.papers] if name == "openalex" else []
        return find

    def by_doi(self, query, limit, key, need_abstract=True):
        if "lookup" in self.fail:
            raise OSError("down")
        dois = query["filter"].removeprefix("doi:").split("|")
        return [paper(p.title, p.text, p.doi, retracted=p.doi in self.retracted) for p in self.papers if p.doi in dois]


class ReviewLLM(FakeLLM):
    """Judges every source as relevant, whatever its id."""

    async def complete(self, prompt, stage):
        if stage == "critic":
            ids = dict.fromkeys(re.findall(r"^\[(s\d+)\]", prompt, re.M))
            return json.dumps({"evaluations": [{"source_id": i, "verdict": "supported", "rationale": "Direct."} for i in ids]}), "fake"
        return await super().complete(prompt, stage)


@pytest.fixture
def databases(monkeypatch):
    fake = Databases()
    for name in ("openalex", "europe_pmc", "arxiv"):
        monkeypatch.setattr(scholar, f"search_{name}", fake.search(name))
    monkeypatch.setattr(checker, "openalex_works", fake.by_doi)

    async def nothing(papers):
        pass

    monkeypatch.setattr(checker, "add_full_texts", nothing)
    monkeypatch.setattr("server.pipeline.add_full_texts", nothing)
    return fake


@pytest.fixture
def client(settings, databases):
    from dataclasses import replace

    with TestClient(create_app(replace(settings, scholar_enabled=True))) as client:
        services = sign_up(client).app.state.services
        llm = ReviewLLM(**{**RESPONSES, "verifier": {"results": [{"claim": f"c{i}", "verdict": "supported", "quote": OLD, "reason": "Stated."} for i in (1, 2)]}})
        services.reviews._llm = services.pipeline._llm = llm
        client.llm = llm
        client.job_id, _ = run(client, llm, documents=[])
        yield client


def settled(client):
    for _ in range(200):
        state = client.get(f"/api/reviews/{client.job_id}").json()
        if state["updates"] and state["updates"][0]["status"] != "running":
            return state, client.get(f"/api/analyses/{state['updates'][0]['id']}").json()
        time.sleep(.02)
    raise AssertionError("the check did not finish")


def watch(client, days=30):
    response = client.put(f"/api/reviews/{client.job_id}", json={"days": days})
    assert response.status_code == 200, response.text
    return settled(client)


def add_new_paper(client, databases):
    databases.papers.append(paper("No change in tau after sleep deprivation in volunteers", NEW, "10.1000/new"))
    client.llm.responses["analyst"] = {"effects": [
        {"claim": "c1", "paper": "s1", "quote": NEW}, {"claim": "c1", "paper": "s9", "quote": NEW}, {"claim": "c2", "paper": "s1", "quote": "This is not in the paper at all."}]}
    client.llm.responses["verifier"] = {"results": [{"claim": "c1", "verdict": "contradicted", "quote": NEW, "reason": "No change."}]}


def test_quiet_check_is_not_news(client, databases):
    state, update = watch(client)
    result = update["result"]
    assert update["status"] == "done" and result["sources"] == result["retractions"] == [] and result["retractionsChecked"]
    assert state["watch"]["unread"] is None and state["watch"]["next_run"] - state["watch"]["last_checked"] == pytest.approx(30 * 86_400)
    assert client.get("/api/news").json() == {"items": []}
    assert databases.since[-1] == result["since"] < time.strftime("%Y-%m-%d")


def test_new_paper_and_retraction_are_reported_once(client, databases):
    add_new_paper(client, databases)
    databases.retracted = {"10.1000/old"}
    state, update = watch(client)
    result = update["result"]
    assert [s["title"] for s in result["sources"]] == ["No change in tau after sleep deprivation in volunteers"]
    [effect] = result["effects"]  # the unknown paper and the invented quotation were dropped
    assert effect["verdict"] == "contradicted" and "[s1]" not in effect["text"] and effect["quote"] == NEW.rstrip(".")
    [retraction] = result["retractions"]
    assert retraction["doi"] == "10.1000/old" and len(retraction["claims"]) == 2
    assert (state["updates"][0]["papers"], state["updates"][0]["retractions"], state["updates"][0]["challenges"]) == (1, 1, 1)
    [item] = client.get("/api/news").json()["items"]
    assert item["kind"] == "update" and item["id"] == update["id"]
    assert client.post(f"/api/reviews/{client.job_id}/read").status_code == 204 and client.get("/api/news").json()["items"] == []
    assert client.post(f"/api/reviews/{client.job_id}/check").status_code == 202
    _, again = settled(client)
    assert again["id"] != update["id"] and again["result"]["sources"] == again["result"]["retractions"] == []


def test_outages_are_shown_and_the_period_is_searched_again(client, databases):
    databases.fail = {"arxiv", "lookup"}
    _, update = watch(client)
    assert update["result"]["failed"] == ["arXiv"] and not update["result"]["retractionsChecked"]
    watches = client.app.state.services.reviews.watches
    [stored] = watches.due(9e12)
    assert stored.covered_until is None
    databases.fail = {"openalex", "europe_pmc", "arxiv", "lookup"}
    client.post(f"/api/reviews/{client.job_id}/check")
    state, update = settled(client)
    assert update["status"] == "error" and "tomorrow" in update["error"]
    assert state["watch"]["next_run"] == pytest.approx(time.time() + 86_400, abs=60)


def test_schedule_runs_only_what_is_due(client, databases):
    watch(client, 7)
    reviews = client.app.state.services.reviews
    add_new_paper(client, databases)
    client.portal.call(reviews.run_due, time.time() + 6 * 86_400)
    assert len(client.get(f"/api/reviews/{client.job_id}").json()["updates"]) == 1
    client.portal.call(reviews.run_due, time.time() + 8 * 86_400)
    state, update = settled(client)
    assert len(state["updates"]) == 2 and state["watch"]["unread"] == update["id"]
    # Changing the interval counts from the last check; stopping keeps past updates.
    client.put(f"/api/reviews/{client.job_id}", json={"days": 90})
    state = client.get(f"/api/reviews/{client.job_id}").json()
    assert state["watch"]["next_run"] - state["watch"]["last_checked"] == pytest.approx(90 * 86_400) and len(state["updates"]) == 2
    assert client.delete(f"/api/reviews/{client.job_id}").status_code == 204
    assert client.get(f"/api/reviews/{client.job_id}").json()["watch"] is None
    assert client.post(f"/api/reviews/{client.job_id}/check").status_code == 409


def test_reviews_are_private_and_validated(client):
    assert client.put(f"/api/reviews/{client.job_id}", json={"days": 1}).status_code == 422
    client.cookies.clear()
    assert client.get(f"/api/reviews/{client.job_id}").status_code == 401
    sign_up(client, "b@example.org")
    for method, path, body in [("GET", "", None), ("PUT", "", {"days": 7}), ("DELETE", "", None), ("POST", "/check", None)]:
        assert client.request(method, f"/api/reviews/{client.job_id}{path}", json=body).status_code == 404


def test_date_limits_reach_each_database(monkeypatch):
    asked = []

    class Answer:
        content = b"<feed xmlns='http://www.w3.org/2005/Atom'/>"

        def json(self):
            return {"results": [], "resultList": {"result": []}, "data": []}

    monkeypatch.setattr(scholar, "_get", lambda url, params, headers=None: asked.append(str(params)) or Answer())
    for search in (scholar.search_openalex, scholar.search_europe_pmc, scholar.search_arxiv, scholar.search_semantic_scholar):
        search("tau sleep", 5, None, "2026-01-31")
        search("tau sleep", 5, None)
    assert "from_publication_date:2026-01-31" in asked[0] and "FIRST_PDATE:[2026-01-31 TO" in asked[2]
    assert "submittedDate:[202601310000 TO" in asked[4] and "'2026-01-31:'" in asked[6]
    assert not any("2026" in text for text in asked[1::2])

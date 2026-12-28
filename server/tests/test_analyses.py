import asyncio
import csv
import io
import json
import sqlite3
import time

import pytest
from docx import Document
from fastapi.testclient import TestClient

from server.analyses.corpus import Corpus
from server.analyses.disagreement import map_disagreement
from server.analyses.evidence_table import build_table, table_to_csv
from server.analyses.viva import Work, ask, assess
from server.db import Database
from server.main import create_app
from server.models import Passage, Record
from server.reports.references import inverted_name, to_bibtex, to_ris

from .conftest import FakeLLM
from .test_api import DOCUMENTS, PASSWORD, RESPONSES, run, sign_up

YES, NO = "Sleep loss raised tau in twenty healthy adults.", "Sleep loss had no effect on tau in older adults."


def corpus():
    def record(title, text, **details):
        return Record(title=title, url="https://doi.org/10.1/x", source_type="scholarly", access="abstract", passages=[Passage(text, section="Abstract")], **details)
    return Corpus("Does sleep loss raise tau?", {"s1": record("=Paper A", YES, authors=["A. Lee"]), "s2": record("Paper B", NO)})


def collect(generator):
    async def last():
        return [item async for item in generator][-1]
    return asyncio.run(last())


def test_table_shows_only_cells_with_a_real_quotation():
    rows = [
        {"source_id": "s1", "method": {"value": "", "quote": ""}, "sample": {"value": "20 adults", "quote": YES},
         "finding": {"value": "Tau rose by 40%", "quote": YES}, "limitations": {"value": "Small", "quote": "The authors note a small sample here."}},
        "junk", {"source_id": "s9"}]
    table = collect(build_table(FakeLLM(extractor={"rows": rows}), corpus()))
    row = table["rows"]["s1"]
    assert row["sample"]["value"] == "20 adults"  # the paper says "twenty"
    assert row["method"] == {"value": None, "note": "Not stated in the text read"}
    assert row["finding"]["value"] is None and row["limitations"]["value"] is None  # invented figure, invented quotation
    assert table["failed"] == 1 and set(table["rows"]) == {"s1"}
    lines = list(csv.DictReader(io.StringIO(table_to_csv(table).lstrip("\ufeff"))))
    assert lines[0]["Title"] == "'=Paper A" and lines[0]["Sample or material"] == "20 adults" and lines[0]["Sample or material: quotation"] == YES.rstrip(".")
    assert lines[1]["Method"] == "Not extracted"


def position(stance, source_id, quote):
    return {"stance": stance, "evidence": [{"source_id": source_id, "quote": quote}]}


def test_map_keeps_only_disagreements_between_papers_that_really_say_so():
    raised, unchanged = position("Tau rises.", "s1", YES), position("Tau does not change.", "s2", NO)
    analyst = {"issues": [
        {"question": "Does tau rise?", "positions": [raised, unchanged], "reasons": [
            {"factor": "sample", "explanation": "s1 studied healthy adults, [s2] older ones."}, {"factor": "luck", "explanation": "x"}]},
        {"question": "Invented quotation?", "positions": [raised, position("Falls.", "s2", "This sentence is nowhere in the paper.")]},
        {"question": "One paper only?", "positions": [raised, position("Unsure.", "s1", YES)]},
    ], "agreements": [{"statement": "Both studied tau.", "evidence": [{"source_id": "s1", "quote": YES}, {"source_id": "s2", "quote": NO}]}]}
    llm = FakeLLM(analyst=analyst, verifier={"results": [
        {"claim": "c1", "verdict": "supported", "quote": YES}, {"claim": "c2", "verdict": "supported", "quote": NO}]})
    _, result = collect(map_disagreement(llm, corpus()))
    [issue] = result["issues"]
    assert issue["question"] == "Does tau rise?" and [p["evidence"][0]["verdict"] for p in issue["positions"]] == ["supported", "supported"]
    assert issue["reasons"] == [{"factor": "Who was studied", "explanation": "Lee studied healthy adults, “Paper B” older ones."}] and result["dropped"] == 2
    assert len(result["agreements"][0]["evidence"]) == 2
    # A short stance shares no words with its passage, so it needs the question and the quoted passage.
    assert "Does tau rise? Tau rises." in llm.prompts["verifier"] and YES in llm.prompts["verifier"]
    # The second check can overrule the first model.
    llm.responses["verifier"] = {"results": [{"claim": "c2", "verdict": "contradicted", "quote": NO}]}
    assert collect(map_disagreement(llm, corpus()))[1]["issues"] == []


def test_viva_starts_from_weak_claims_and_quotes_only_real_text():
    claim = {"text": "Sleep loss causes dementia [s1].", "verdict": "partial", "reason": "Too strong.", "quote": YES, "source_ids": ["s1"]}
    llm = FakeLLM(
        analyst={"questions": [{"question": "Why causes?", "focus": "causation", "why": "Tests logic.", "claim": "c1"}, {"question": "", "claim": "c9"}]})
    result = asyncio.run(ask(llm, Work("My work", [claim, {**claim, "verdict": "supported", "text": "Fine claim"}], [])))
    assert "Fine claim" not in llm.prompts["analyst"]
    [question] = result["questions"]
    assert question["claim"] == claim and question["focus"] == "Causation"
    library = {"s1": [Passage(YES)], "s2": [Passage(NO)]}
    feedback = {"rating": "Weak", "strengths": [], "gaps": ["Name the design."], "follow_up": "And mice?", "quote": NO}
    llm.responses["analyst"] = feedback
    assert asyncio.run(assess(llm, question, "It simply does.", library))["evidence"] is None  # s2 is not what the claim cites
    llm.responses["analyst"] = {**feedback, "quote": YES}
    attempt = asyncio.run(assess(llm, question, "It simply does.", library))
    assert attempt["evidence"]["quote"] == YES.rstrip(".") and attempt["rating"] == "weak"


def test_reference_exports():
    assert [inverted_name(n) for n in ("Wang HJ", "Omonigho M. Bubu", "J. van der Berg", "Smith, J.", "WHO")] == [
        "Wang, H. J.", "Bubu, Omonigho M.", "van der Berg, J.", "Smith, J.", "WHO"]
    record = Record(title="Tau & {sleep}\n50%", url="https://doi.org/10.1/a_b", source_type="scholarly", access="abstract", authors=["Wang HJ", "A. Lee"], year=2020, venue="Brain", doi="10.1/a_b")
    upload = Record(title="mine.pdf", url="local://document", source_type="submitted_document", access="full_text")
    bib = to_bibtex([record, record, upload])
    assert "@article{wang2020sleep,\n" in bib and "@article{wang2020sleep2,\n" in bib and "@misc{minepdf," in bib.replace("mine,", "minepdf,")
    assert r"title = {{Tau \& \{sleep\} 50\%}}" in bib and "author = {Wang, H. J. and Lee, A.}" in bib and "local://" not in bib
    ris = to_ris([record, upload])
    assert ris.startswith("TY  - JOUR\r\nTI  - Tau & {sleep} 50%\r\nAU  - Wang, H. J.\r\n") and ris.count("ER  - ") == 2


# --- through the API -------------------------------------------------------------


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield sign_up(client)


def finished(client, analysis_id):
    for _ in range(200):
        analysis = client.get(f"/api/analyses/{analysis_id}").json()
        if analysis["status"] not in {"running", "ready"}:
            return analysis
        time.sleep(.02)
    raise AssertionError("the analysis did not finish")


def with_llm(client, **responses):
    client.app.state.services.runner._llm = FakeLLM(**responses)


def test_projects_group_work_and_deleting_one_keeps_it(client):
    project = client.post("/api/projects", json={"name": " Thesis "}).json()
    assert project["name"] == "Thesis" and client.post("/api/projects", json={"name": " "}).status_code == 422
    inside, _ = run(client, FakeLLM(**RESPONSES), project_id=project["id"])
    outside, _ = run(client, FakeLLM(**RESPONSES))
    file = client.post(f"/api/documents?name=a.txt&project_id={project['id']}", content=b"Sleep loss raised tau in all adults.").json()
    path = f"/api/projects/{project['id']}"
    assert client.patch(path, json={"notes": "Ask about dose"}).status_code == 204
    detail = client.get(path).json()
    assert [r["id"] for r in detail["runs"]] == [inside] and [d["id"] for d in detail["documents"]] == [file["id"]] and detail["notes"] == "Ask about dose"
    assert client.patch(f"/api/research/{outside}", json={"project_id": project["id"]}).status_code == 204
    assert client.get("/api/projects").json()["projects"][0]["runs"] == 2
    assert client.patch(f"/api/research/{outside}", json={"project_id": "missing"}).status_code == 404
    assert client.get(f"{path}/references.bib").text.count("@misc") == 1  # the same pasted text in both runs
    assert client.delete(path).status_code == 204
    assert client.get(f"/api/research/{inside}").json()["project_id"] is None and len(client.get("/api/documents").json()["documents"]) == 1


def test_analyses_on_a_run(client):
    job_id, _ = run(client, FakeLLM(**RESPONSES))
    with_llm(client, extractor={"rows": [{"source_id": "s1", "finding": {"value": "Tau rose by 50%", "quote": DOCUMENTS[0]}}]}, analyst={
        "questions": [{"question": "Why 50%?", "focus": "scope", "why": "w", "claim": "c1"}]})
    table = finished(client, client.post("/api/analyses", json={"kind": "table", "target": f"job:{job_id}"}).json()["id"])
    assert table["status"] == "done" and table["result"]["rows"]["s1"]["finding"]["value"] == "Tau rose by 50%"
    assert "Tau rose by 50%" in client.get(f"/api/analyses/{table['id']}/table.csv").text
    # The run's other source was judged too weak, so there is nothing to compare.
    response = client.post("/api/analyses", json={"kind": "map", "target": f"job:{job_id}"})
    assert response.status_code == 422 and "two papers" in response.json()["detail"]
    viva = finished(client, client.post("/api/analyses", json={"kind": "viva", "target": f"job:{job_id}"}).json()["id"])
    assert viva["result"]["questions"][0]["claim"]["verdict"] == "partial" and "private" not in viva
    answers = f"/api/analyses/{viva['id']}/answers"
    assert client.post(answers, json={"question": 0, "answer": "Because the trial measured it."}).status_code == 422  # no usable feedback
    with_llm(client, analyst={"rating": "strong", "quote": DOCUMENTS[0]})
    reply = client.post(answers, json={"question": 0, "answer": "Because the trial measured it."}).json()
    assert reply["result"]["questions"][0]["attempts"][0]["evidence"]["quote"] == DOCUMENTS[0].rstrip(".")
    assert client.post(answers, json={"question": 5, "answer": "Because the trial measured it."}).status_code == 422
    assert {a["kind"] for a in client.get(f"/api/analyses?target=job:{job_id}").json()["analyses"]} == {"table", "viva"}
    assert client.delete(f"/api/analyses/{viva['id']}").status_code == 204 and client.get(f"/api/analyses/{viva['id']}").status_code == 404


def test_draft_audit_through_the_api(client):
    draft = (
        "Sleep loss raised tau by 90% (Smith, 2020).\nReferences\nSmith, J. (2020). Sleep deprivation raised tau in volunteers. Brain.\n"
        "Lee, A. (2019). Naps and memory in older people. Sleep.\n")
    added = client.post("/api/audits?name=ch1.txt", content=draft.encode())
    assert added.status_code == 201 and added.json()["status"] == "ready" and "private" not in added.json()
    audit_id = added.json()["id"]
    text = f"Sleep deprivation raised tau in volunteers. J. Smith. {DOCUMENTS[0]}"
    document = client.post("/api/documents?name=smith.txt", content=text.encode()).json()
    with_llm(client, verifier={"results": [{"claim": "c1", "verdict": "supported", "quote": DOCUMENTS[0], "reason": "Stated."}]}, analyst={
        "questions": [{"question": "Where does 90% come from?", "claim": "c1"}]})
    assert client.post(f"/api/audits/{audit_id}/start", json={"document_ids": ["missing"]}).status_code == 422
    assert client.post(f"/api/audits/{audit_id}/start", json={"document_ids": [document["id"]]}).status_code == 202
    result = finished(client, audit_id)["result"]
    assert result["references"][0]["status"] == "uploaded" and result["references"][1]["status"] == "skipped"
    [claim] = result["claims"]
    assert claim["verdict"] == "partial" and "90" in claim["reason"] and "plain" not in claim
    viva = finished(client, client.post("/api/analyses", json={"kind": "viva", "target": f"audit:{audit_id}"}).json()["id"])
    assert viva["result"]["questions"][0]["claim"]["text"].startswith("Sleep loss raised tau by 90%")
    empty = client.post("/api/audits?name=x.txt", content=b"No citations in this one at all.").json()["id"]
    assert client.post(f"/api/audits/{empty}/start", json={}).status_code == 422


def test_other_accounts_cannot_reach_projects_or_analyses(client):
    project = client.post("/api/projects", json={"name": "Mine"}).json()["id"]
    audit_id = client.post("/api/audits?name=x.txt", content=b"A private draft sentence.").json()["id"]
    job_id, _ = run(client, FakeLLM(**RESPONSES))
    client.cookies.clear()
    assert client.get("/api/projects").status_code == 401 and client.get(f"/api/analyses/{audit_id}").status_code == 401
    sign_up(client, "b@example.org")
    assert client.get("/api/projects").json()["projects"] == [] and client.get("/api/analyses").json()["analyses"] == []
    for method, path, body in [
        ("GET", f"/api/projects/{project}", None), ("PATCH", f"/api/projects/{project}", {"name": "x"}), ("DELETE", f"/api/projects/{project}", None),
        ("GET", f"/api/projects/{project}/references.bib", None), ("GET", f"/api/analyses/{audit_id}", None),
        ("DELETE", f"/api/analyses/{audit_id}", None), ("PATCH", f"/api/analyses/{audit_id}", {"project_id": None}),
        ("POST", f"/api/audits/{audit_id}/start", {}), ("POST", "/api/analyses", {"kind": "table", "target": f"job:{job_id}"}),
        ("POST", "/api/analyses", {"kind": "viva", "target": f"audit:{audit_id}"}), ("POST", "/api/analyses", {"kind": "table", "target": f"project:{project}"}),
        ("PATCH", f"/api/research/{job_id}", {"project_id": None}), ("GET", f"/api/research/{job_id}/report.docx", None),
        ("POST", "/api/research", {"query": "A question", "project_id": project}), ("POST", f"/api/audits?name=x.txt&project_id={project}", None),
        ("POST", f"/api/documents?name=x.txt&project_id={project}", None),
    ]:
        assert client.request(method, path, json=body).status_code == 404, (method, path)


def test_report_exports(client):
    job_id, _ = run(client, FakeLLM(**RESPONSES))
    document = Document(io.BytesIO(client.get(f"/api/research/{job_id}/report.docx").content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "Tau rose by 50% [1] [citation needed]." in text and "Partly supported: " in text and "[1] Pasted text 1." in text
    assert client.get(f"/api/research/{job_id}/report.bib").text.startswith("@misc{") and client.get(f"/api/research/{job_id}/report.ris").status_code == 200
    assert client.get(f"/api/research/{job_id}/report.exe").status_code == 404


def test_interrupted_analysis_can_be_seen_and_restarted(settings):
    with TestClient(create_app(settings)) as client:
        sign_up(client)
        analysis_id = client.post("/api/audits?name=x.txt", content=b"A sentence here.").json()["id"]
        client.app.state.services.db.execute("UPDATE analyses SET status = 'running'")
    with TestClient(create_app(settings)) as client:
        client.post("/api/auth/login", json={"email": "a@example.org", "password": PASSWORD})
        analysis = client.get(f"/api/analyses/{analysis_id}").json()
        assert analysis["status"] == "error" and "restarted" in analysis["error"]


def test_older_databases_are_upgraded(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT, password_hash TEXT, created_at REAL);"
        "CREATE TABLE jobs (id TEXT PRIMARY KEY, owner TEXT, created_at REAL NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL);"
        "INSERT INTO jobs VALUES ('j', 'u', 1, 'done', '{}');")
    old.close()
    for _ in range(2):  # opening it again must not fail
        database = Database(path)
        assert database.execute("SELECT id, project_id FROM jobs") == [("j", None)]
        database.close()

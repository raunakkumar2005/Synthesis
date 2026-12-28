import asyncio
import dataclasses
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import WebSocket
from fastapi.testclient import TestClient

from server.accounts import Accounts
from server.api import routes
from server.db import Database
from server.documents import DocumentStore, UnreadableDocumentError
from server.main import create_app
from server.models import Job
from server.retrieval.passages import split_passages
from server.store import INTERRUPTED, JobStore

from .conftest import FakeLLM, make_pdf

DOCUMENTS = ["Sleep deprivation raised tau by 50% in healthy volunteers.", "Tau clearance falls when sleep is short."]
PASSWORD = "correct horse battery"
RESPONSES = {
    "planner": {"angles": ["tau", "clearance"], "queries": ["tau sleep"], "rationale": "Two views."},
    "critic": {"evaluations": [
        {"source_id": "s1", "verdict": "supported", "rationale": "Direct."},
        {"source_id": "s2", "verdict": "unverified", "rationale": "Weak."},
    ]},
    "writer": {"abstract": "Sleep deprivation raised tau [s1].", "sections": [
        {"heading": "H", "body": "Tau rose by 50% [s1] [s2].", "citation": "s1"}]},
    "verifier": {"results": [
        {"claim": "c1", "verdict": "supported", "quote": DOCUMENTS[0], "reason": "Stated."},
        {"claim": "c2", "verdict": "partial", "quote": DOCUMENTS[0], "reason": "Volunteers only."}]},
}


def sign_up(client, email="a@example.org"):
    response = client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201
    return client


def run(client, llm=None, **body):
    if llm:
        client.app.state.services.pipeline._llm = llm
    created = client.post("/api/research", json={"query": "Does sleep affect tau?", **({"documents": DOCUMENTS} | body)})
    assert created.status_code == 202, created.text
    job_id = created.json()["jobId"]
    messages = []
    with client.websocket_connect(f"/api/research/{job_id}/stream") as socket:
        while not messages or messages[-1]["type"] not in {"complete", "error"}:
            messages.append(socket.receive_json())
    return job_id, messages


@pytest.fixture
def anonymous(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def client(anonymous):
    return sign_up(anonymous)


def test_full_run(client):
    llm = FakeLLM(**RESPONSES)
    job_id, messages = run(client, llm)
    assert messages[-1]["type"] == "complete"
    job = client.get(f"/api/research/{job_id}").json()
    assert job["status"] == "done" and "owner" not in job
    assert [e["agent"] for e in job["events"]] == ["Planner", "Researcher", "Critic", "Writer", "Verifier"]
    assert [r["id"] for r in job["report"]["references"]] == ["s1"]
    # The rejected source was withheld from the writer, and citing it is flagged.
    assert "[s2]" not in llm.prompts["writer"].split("Evidence:")[-1]
    assert job["report"]["sections"][0]["body"] == "Tau rose by 50% [s1] [citation needed]."
    assert [(c["field"], c["verdict"]) for c in job["report"]["claims"]] == [("sections.0", "supported"), ("abstract", "partial")]
    metrics = job["report"]["metrics"]
    assert metrics["invalidCitations"] == 1 and metrics["claims"]["supported"] == 1
    tex = client.get(f"/api/research/{job_id}/report.tex").text
    assert r"\cite{s1}" in tex and "Partly supported" in tex and "1 of 2 cited claims" in tex
    [summary] = client.get("/api/research").json()["runs"]
    assert summary["id"] == job_id and "sources" not in summary


def test_run_without_any_llm_is_honest(client):
    _, messages = run(client)
    job = messages[-1]["job"]
    assert {s["critic_verdict"] for s in job["sources"]} == {"not_assessed"}
    assert "not a synthesis" in job["report"]["abstract"] and "claims" not in job["report"]


def test_verifier_failure_keeps_the_report(client):
    _, messages = run(client, FakeLLM(**{**RESPONSES, "verifier": None}))
    job = messages[-1]["job"]
    assert job["status"] == "done" and {c["verdict"] for c in job["report"]["claims"]} == {"not_checked"}


def test_run_without_evidence(client):
    _, messages = run(client, documents=[])
    job = messages[-1]["job"]
    assert job["status"] == "done" and job["sources"] == [] and job["report"]["sections"] == []
    assert "Including web pages may help" in job["events"][1]["reasoning"]


def test_failure_hides_internals_and_late_stream_closes(client):
    class Broken:
        async def complete(self, prompt, stage):
            raise RuntimeError("secret detail")

    job_id, messages = run(client, Broken())
    assert messages[-1]["type"] == "error" and "secret" not in messages[-1]["message"]
    with client.websocket_connect(f"/api/research/{job_id}/stream") as socket:
        assert [socket.receive_json()["type"] for _ in range(2)] == ["snapshot", "error"]
        assert socket.receive()["type"] == "websocket.close"


def test_idle_stream_unsubscribes_on_disconnect(monkeypatch):
    job = Job(id="run", query="A research question", owner="owner")
    services = SimpleNamespace(store=SimpleNamespace(get=lambda job_id, owner: job))
    monkeypatch.setattr(routes, "get_services", lambda socket: services)
    monkeypatch.setattr(routes, "optional_user", lambda socket: SimpleNamespace(id=job.owner))

    async def exercise():
        incoming = asyncio.Queue()
        incoming.put_nowait({"type": "websocket.connect"})

        async def send(message):
            if message["type"] == "websocket.send":
                assert len(job.subscribers) == 1
                incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})

        socket = WebSocket({"type": "websocket"}, incoming.get, send)
        await asyncio.wait_for(routes.stream_research(socket, job.id), timeout=2)
        assert not job.subscribers

    asyncio.run(exercise())


def test_everything_private_needs_sign_in(anonymous):
    for method, path in [
        ("GET", "/api/research"), ("POST", "/api/research"), ("GET", "/api/research/x"), ("GET", "/api/research/x/report.tex"),
        ("GET", "/api/documents"), ("POST", "/api/documents?name=x"), ("GET", "/api/documents/x/file"),
        ("DELETE", "/api/documents/x"), ("GET", "/api/auth/me"),
    ]:
        assert anonymous.request(method, path).status_code == 401, path
    with pytest.raises(Exception), anonymous.websocket_connect("/api/research/x/stream"):
        pass


def test_accounts_cannot_see_each_other(client):
    document = client.post("/api/documents?name=a.pdf", content=make_pdf(["Tau rose after sleep loss. " * 6])).json()
    job_id, _ = run(client, FakeLLM(**RESPONSES))
    client.cookies.clear()
    sign_up(client, "b@example.org")
    assert client.get("/api/research").json()["runs"] == []
    assert client.get(f"/api/research/{job_id}").status_code == 404
    assert client.get(f"/api/research/{job_id}/report.tex").status_code == 404
    with pytest.raises(Exception), client.websocket_connect(f"/api/research/{job_id}/stream"):
        pass
    assert client.get("/api/documents").json()["documents"] == []
    assert client.get(f"/api/documents/{document['id']}/file").status_code == 404
    assert client.delete(f"/api/documents/{document['id']}").status_code == 404
    assert client.post("/api/research", json={"query": "steal it", "document_ids": [document["id"]]}).status_code == 404


def test_sign_in_out_and_errors(anonymous):
    client = sign_up(anonymous, "  A@Example.org ")
    cookie = client.cookies["synthesis_session"]
    assert client.get("/api/auth/me").json() == {"email": "a@example.org"}
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("synthesis_session", cookie)
    assert client.get("/api/auth/me").status_code == 401  # the old cookie is dead, not merely deleted
    client.cookies.clear()
    login = lambda email, password: client.post("/api/auth/login", json={"email": email, "password": password})
    wrong, unknown = login("a@example.org", "nope"), login("x@example.org", "nope")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    response = login("a@example.org", PASSWORD)
    assert response.status_code == 200 and "HttpOnly" in response.headers["set-cookie"] and "SameSite=lax" in response.headers["set-cookie"]
    register = lambda email, password: client.post("/api/auth/register", json={"email": email, "password": password})
    assert register("a@example.org", PASSWORD).status_code == 409
    assert register("c@example.org", "short").status_code == 422
    assert register("not-an-email", PASSWORD).status_code == 422
    for _ in range(12):
        last = login("a@example.org", "nope")
    assert last.status_code == 429


def test_registration_can_be_closed(settings):
    with TestClient(create_app(dataclasses.replace(settings, allow_registration=False))) as client:
        assert client.get("/api/auth/config").json() == {"registration": False}
        assert client.post("/api/auth/register", json={"email": "a@example.org", "password": PASSWORD}).status_code == 403


def test_other_websites_cannot_use_the_session(client):
    evil = {"Origin": "https://evil.example"}
    assert client.post("/api/auth/logout", headers=evil).status_code == 403
    with pytest.raises(Exception), client.websocket_connect("/api/research/x/stream", headers=evil):
        pass
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout", headers={"Origin": "http://localhost:8443"}).status_code == 204


def test_passwords_and_sessions_are_not_stored_readably(client, settings):
    raw = settings.database_path.read_bytes()
    assert PASSWORD.encode() not in raw and client.cookies["synthesis_session"].encode() not in raw


def test_password_reset_signs_out(client):
    accounts: Accounts = client.app.state.services.accounts
    assert accounts.reset_password("a@example.org", "another password") and not accounts.reset_password("z@example.org", "x")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@example.org", "password": "another password"}).status_code == 200


def test_uploaded_pdf_is_cited_by_page(client):
    pdf = make_pdf(["Introduction to the study of sleep in people. " * 4, "Total tau rose by 50% after sleep loss."])
    document = client.post("/api/documents?name=study.pdf", content=pdf).json()
    assert document["pages"] == 2 and client.get("/api/documents").json()["documents"] == [document]
    opened = client.get(f"/api/documents/{document['id']}/file")
    assert opened.content == pdf and opened.headers["content-type"] == "application/pdf"
    responses = {**RESPONSES, "verifier": {"results": [
        {"claim": "c1", "verdict": "supported", "quote": "Total tau rose by 50% after sleep loss.", "reason": ""}]}}
    _, messages = run(client, FakeLLM(**responses), documents=[], document_ids=[document["id"]])
    job = messages[-1]["job"]
    assert job["sources"][0]["title"] == "study.pdf" and job["sources"][0]["document_id"] == document["id"]
    assert job["report"]["claims"][0]["page"] == 2
    assert client.delete(f"/api/documents/{document['id']}").status_code == 204
    assert client.get(f"/api/documents/{document['id']}/file").status_code == 404


def test_upload_errors(client, monkeypatch):
    monkeypatch.setattr("server.api.documents.MAX_BYTES", 2_000_000)
    assert client.post("/api/documents?name=x", content=b"x" * 2_000_001).status_code == 413
    assert "Only PDF" in client.post("/api/documents?name=x.docx", content=b"PK\x03\x04\x00\xff").json()["detail"]
    assert client.post("/api/documents?name=x.txt", content=b"  ").status_code == 422
    assert client.post("/api/documents?name=x.txt", content="Notes β".encode()).json()["pages"] is None


def test_concurrent_uploads_respect_document_limit(settings, monkeypatch):
    monkeypatch.setattr("server.documents.MAX_PER_USER", 1)
    ready = threading.Barrier(2, timeout=5)

    def extract(text):
        ready.wait()
        return split_passages(text)

    monkeypatch.setattr("server.documents.split_passages", extract)
    db = Database(settings.database_path)
    try:
        owner = Accounts(db).register("a@example.org", PASSWORD).id
        store = DocumentStore(db, settings.database_path.parent / "files")

        def upload(name):
            try:
                return store.add(owner, name, b"Some research notes.")
            except UnreadableDocumentError as exc:
                assert "up to 1 documents" in str(exc)
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            uploaded = [document for document in pool.map(upload, ["a.txt", "b.txt"]) if document]
        assert len(uploaded) == 1
        assert store.list(owner) == uploaded
    finally:
        db.close()


def test_jobs_and_sessions_survive_restart(settings):
    with TestClient(create_app(settings)) as first:
        job_id, _ = run(sign_up(first), FakeLLM(**RESPONSES))
        before, cookies = first.get(f"/api/research/{job_id}").json(), dict(first.cookies)
    with TestClient(create_app(settings), cookies=cookies) as second:
        assert second.get(f"/api/research/{job_id}").json() == before


def test_interrupted_jobs_are_closed(settings):
    db = Database(settings.database_path)
    user, store = Accounts(db).register("a@example.org", PASSWORD), JobStore(db)
    store.add(Job(id="old", query="q", status="running", owner=user.id))
    store.add(Job(id="written", query="q", status="running", stage="verifying", owner=user.id, report={"metrics": {}}))
    db.close()
    with TestClient(create_app(settings)) as client:
        client.post("/api/auth/login", json={"email": "a@example.org", "password": PASSWORD})
        old, written = (client.get(f"/api/research/{i}").json() for i in ("old", "written"))
    assert old["status"] == "error" and old["error"] == INTERRUPTED
    assert written["status"] == written["stage"] == "done"


def test_limits_and_validation(settings):
    body = {"query": "Does sleep affect tau?"}
    with TestClient(create_app(dataclasses.replace(settings, jobs_per_hour=1))) as client:
        sign_up(client)
        assert client.post("/api/research", json={"query": "    "}).status_code == 422
        assert client.post("/api/research", json=body).status_code == 202
        assert client.post("/api/research", json=body).status_code == 429
    with TestClient(create_app(dataclasses.replace(settings, max_active_jobs=0))) as client:
        client.post("/api/auth/login", json={"email": "a@example.org", "password": PASSWORD})
        assert client.post("/api/research", json=body).status_code == 503

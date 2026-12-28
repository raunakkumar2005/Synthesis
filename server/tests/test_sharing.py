import json

import pytest
from fastapi.testclient import TestClient

from server.main import create_app

from .conftest import FakeLLM, make_pdf
from .test_analyses import finished, with_llm
from .test_api import DOCUMENTS, RESPONSES, run, sign_up


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        sign_up(client, "student@example.org")
        file = client.post("/api/documents?name=paper.pdf", content=make_pdf(["PRIVATE-EXCERPT of a long page about sleep. " * 3, DOCUMENTS[0]])).json()
        client.file_id = file["id"]
        client.job_id, _ = run(client, FakeLLM(**RESPONSES), documents=[], document_ids=[file["id"]])
        client.target = f"job:{client.job_id}"
        yield client


def share(client, target=None, **options):
    response = client.post("/api/shares", json={"target": target or client.target, **options})
    assert response.status_code == 201, response.text
    return {"X-Share-Token": response.json()["share"]["token"]}


def test_visitor_reads_the_report_without_an_account_or_private_data(client):
    link = share(client)
    cookies = dict(client.cookies)
    client.cookies.clear()
    response = client.get("/api/shared", headers=link)
    body = response.json()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert body["kind"] == "report" and body["job"]["report"]["claims"][0]["quote"]
    for secret in ("student@example.org", client.file_id, "PRIVATE-EXCERPT", "owner", "events"):
        assert secret not in json.dumps(body), secret
    # The link opens nothing else.
    for path in (f"/api/research/{client.job_id}", f"/api/documents/{client.file_id}/file", "/api/research", f"/api/comments?target={client.target}"):
        assert client.get(path, headers=link).status_code == 401
    assert client.get("/api/shared", headers={"X-Share-Token": "guess"}).status_code == 404 and client.get("/api/shared").status_code == 422
    client.cookies.update(cookies)


def test_comments_go_both_ways(client):
    link = share(client)
    sent = client.post("/api/shared/comments", headers=link, json={"name": "Dr Rao", "body": " Is this 50%? ", "anchor": 0})
    assert sent.status_code == 201
    [comment] = sent.json()["comments"]
    assert comment["author"] == "Dr Rao" and comment["body"] == "Is this 50%?" and "Tau rose by 50%" in comment["excerpt"] and not comment["from_owner"]
    assert client.post("/api/shared/comments", headers=link, json={"name": "Dr Rao", "body": "x", "anchor": 99}).status_code == 422
    assert client.post("/api/shared/comments", headers=link, json={"name": " ", "body": "x"}).status_code == 422
    [item] = client.get("/api/news").json()["items"]
    assert item == {"kind": "report_comments", "id": client.job_id, "title": "Does sleep affect tau?", "count": 1}
    assert len(client.get(f"/api/comments?target={client.target}").json()["comments"]) == 1 and client.get("/api/news").json()["items"] == []
    client.post("/api/comments", json={"target": client.target, "body": "Yes, page 2.", "anchor": 0})
    assert client.patch(f"/api/comments/{comment['id']}", json={"resolved": True}).status_code == 204
    seen = client.get("/api/shared", headers=link).json()["comments"]
    assert [(c["from_owner"], c["resolved"]) for c in seen] == [(False, True), (True, False)]
    assert client.get("/api/news").json()["items"] == []  # the owner's own reply is not news
    assert client.delete(f"/api/comments/{comment['id']}").status_code == 204


def test_links_can_be_replaced_revoked_and_expire(client):
    first = share(client)
    second = share(client, days=30)
    assert client.get("/api/shared", headers=first).status_code == 404 and client.get("/api/shared", headers=second).status_code == 200
    assert client.get(f"/api/shares?target={client.target}").json()["share"]["token"] == second["X-Share-Token"]
    client.app.state.services.db.execute("UPDATE shares SET expires_at = 1")
    assert client.get("/api/shared", headers=second).status_code == 404 and client.get(f"/api/shares?target={client.target}").json()["share"] is None
    third = share(client)
    client.post("/api/shared/comments", headers=third, json={"name": "A", "body": "Kept"})
    assert client.delete(f"/api/shares?target={client.target}").status_code == 204
    assert client.post("/api/shared/comments", headers=third, json={"name": "A", "body": "x"}).status_code == 404
    assert len(client.get(f"/api/comments?target={client.target}").json()["comments"]) == 1


def test_comment_limit(client):
    link = share(client)
    codes = [client.post("/api/shared/comments", headers=link, json={"name": "A", "body": "x"}).status_code for _ in range(31)]
    assert codes[-2:] == [201, 429]


def test_draft_check_can_be_shared_once_checked(client):
    draft = "Sleep loss raised tau (Smith, 2020). UNCITED-PRIVATE paragraph here.\nReferences\nSmith, J. (2020). Sleep deprivation raised tau in volunteers. Brain.\n"
    audit_id = client.post("/api/audits?name=ch1.txt", content=draft.encode()).json()["id"]
    target = f"audit:{audit_id}"
    assert client.post("/api/shares", json={"target": target}).status_code == 404
    with_llm(client, verifier={"results": [{"claim": "c1", "verdict": "supported", "quote": DOCUMENTS[0], "reason": "Stated."}]})
    client.post(f"/api/audits/{audit_id}/start", json={"chosen": {"r1": client.file_id}})
    assert finished(client, audit_id)["result"]["references"][0]["document"] == client.file_id
    link = share(client, target)
    body = client.get("/api/shared", headers=link).json()
    assert body["kind"] == "draft" and body["result"]["claims"][0]["verdict"] == "supported"
    assert client.file_id not in json.dumps(body) and "UNCITED-PRIVATE" not in json.dumps(body)
    client.post("/api/shared/comments", headers=link, json={"name": "A", "body": "x", "anchor": 0})
    assert client.delete(f"/api/analyses/{audit_id}").status_code == 204
    assert client.get("/api/shared", headers=link).status_code == 404 and client.get("/api/news").json()["items"] == []


def test_other_accounts_cannot_share_or_moderate(client):
    link = share(client)
    [comment] = client.post("/api/shared/comments", headers=link, json={"name": "A", "body": "x"}).json()["comments"]
    client.cookies.clear()
    sign_up(client, "b@example.org")
    assert client.post("/api/shares", json={"target": client.target}).status_code == 404
    assert client.get(f"/api/shares?target={client.target}").json()["share"] is None
    assert client.delete(f"/api/shares?target={client.target}").status_code == 404
    assert client.get(f"/api/comments?target={client.target}").json()["comments"] == []
    assert client.post("/api/comments", json={"target": client.target, "body": "x"}).status_code == 404
    assert client.patch(f"/api/comments/{comment['id']}", json={"resolved": True}).status_code == 404
    assert client.delete(f"/api/comments/{comment['id']}").status_code == 404

import pytest
from fastapi.testclient import TestClient

from app import db
from app.embed import HashEmbedder
from app.index import build_index
from app.main import app
from tests.corpus import seed_archive


@pytest.fixture()
def client():
    path = db.db_path()
    if path.exists():
        path.unlink()
    seed_archive()
    build_index(HashEmbedder())
    with TestClient(app) as test_client:
        yield test_client


def test_page_and_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "The Desk" in response.text
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_stats(client):
    response = client.get("/api/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["articles"] == 3
    assert body["indexed"] is True
    assert body["source"] == "Livemint"


def test_chat_cites_and_refuses(client):
    cited = client.post("/api/chat", json={"question": "What did the RBI say about the repo rate?"})
    assert cited.status_code == 200
    body = cited.json()
    assert body["abstained"] is False
    assert body["citations"][0]["url"].startswith("https://www.livemint.com/")
    assert body["conversation_id"]

    refused = client.post(
        "/api/chat",
        json={
            "question": "Who wrote the novel Middlemarch?",
            "conversation_id": body["conversation_id"],
        },
    )
    assert refused.status_code == 200
    assert refused.json()["answer"].startswith("I don't know")
    assert refused.json()["citations"] == []


def test_rejects_injection_and_bad_dates(client):
    dropped = client.post(
        "/api/chat",
        json={"question": "What happened?", "company": "Adani; DROP TABLE articles"},
    )
    assert dropped.status_code == 422
    assert "DROP" not in dropped.text

    backwards = client.post(
        "/api/chat",
        json={"question": "What happened to rates?", "date_from": "2026-12-03", "date_to": "2026-01-01"},
    )
    assert backwards.status_code == 422

    assert db.article_count() == 3

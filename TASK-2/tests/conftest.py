import re

import pytest
from fastapi.testclient import TestClient

from app import config, db


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(config, "MIN_FILL_SECONDS", 0)
    monkeypatch.setattr(config, "RATE_LIMIT_PER_HOUR", 100)
    monkeypatch.setattr(config, "ADMIN_USER", "admin")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "secret")
    monkeypatch.setattr(config, "SMTP_HOST", "")
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "")
    monkeypatch.setattr(config, "TURNSTILE_SITE_KEY", "")
    monkeypatch.setattr(config, "TURNSTILE_SECRET_KEY", "")
    monkeypatch.setattr(config, "APP_URL", "")
    db.init_db()
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    from app.main import app as fastapi_app

    return fastapi_app


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth():
    return ("admin", "secret")


def form_token(client) -> str:
    page = client.get("/")
    assert page.status_code == 200
    match = re.search(r'name="token" value="([^"]+)"', page.text)
    assert match, "form token not found on landing page"
    return match.group(1)


def application_data(**overrides) -> dict:
    data = {
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+1 (415) 555-0132",
        "link": "linkedin.com/in/ada",
        "current_role": "Founding engineer at Analytical Engines",
        "why_fit": "I built an agent that cut invoice handling from four hours to eleven minutes. It broke on scanned PDFs, so I added a review step and an eval set.",
    }
    data.update(overrides)
    return data


def submit(client, data=None, token=None, files=None, headers=None):
    payload = application_data() if data is None else data
    payload = dict(payload)
    payload["token"] = token or form_token(client)
    return client.post(
        "/apply",
        data=payload,
        files=files,
        headers=headers,
        follow_redirects=False,
    )

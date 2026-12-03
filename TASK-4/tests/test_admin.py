import re

from app import db
from conftest import application_data, submit


def make_ref(client, email="ada@example.com"):
    response = submit(client, data=application_data(email=email))
    assert response.status_code == 303
    return re.search(r"ref=(APP-[A-Z0-9]{6})", response.headers["location"]).group(1)


def test_admin_pages_require_basic_auth(client):
    assert client.get("/admin").status_code == 401
    assert client.get("/admin/export.csv").status_code == 401
    ref = make_ref(client)
    assert client.get(f"/admin/{ref}").status_code == 401
    assert client.get("/admin", auth=("admin", "wrong")).status_code == 401
    assert client.get("/admin", auth=("admin", "secret")).status_code == 200


def test_admin_detail_shows_full_application(client):
    ref = make_ref(client)
    page = client.get(f"/admin/{ref}", auth=("admin", "secret"))
    assert page.status_code == 200
    assert "Ada Lovelace" in page.text
    assert "invoice handling" in page.text
    assert "linkedin.com/in/ada" in page.text
    assert "Candidate auto-reply" in page.text


def test_status_update_persists(client):
    ref = make_ref(client)
    response = client.post(
        f"/admin/{ref}/status",
        data={"status": "shortlisted"},
        auth=("admin", "secret"),
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert db.get_application(ref)["status"] == "shortlisted"

    listed = client.get("/admin?status=shortlisted", auth=("admin", "secret"))
    assert "Ada Lovelace" in listed.text

    bad = client.post(
        f"/admin/{ref}/status",
        data={"status": "ceo"},
        auth=("admin", "secret"),
        follow_redirects=False,
    )
    assert bad.status_code == 400


def test_cross_origin_status_change_is_blocked(client):
    ref = make_ref(client)
    response = client.post(
        f"/admin/{ref}/status",
        data={"status": "passed"},
        headers={"Origin": "https://evil.example"},
        auth=("admin", "secret"),
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert db.get_application(ref)["status"] == "new"


def test_status_change_behind_a_proxy_uses_forwarded_host(client):
    ref = make_ref(client)
    response = client.post(
        f"/admin/{ref}/status",
        data={"status": "shortlisted"},
        headers={"Origin": "https://live.example", "x-forwarded-host": "live.example"},
        auth=("admin", "secret"),
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert db.get_application(ref)["status"] == "shortlisted"


def test_csv_escapes_formula_injection(client):
    ref = make_ref(client)
    with db.db() as conn:
        conn.execute(
            "UPDATE applications SET name = ? WHERE ref = ?",
            ("=HYPERLINK(\"http://evil\")", ref),
        )
    csv = client.get("/admin/export.csv", auth=("admin", "secret"))
    assert "\"'=HYPERLINK" in csv.text


def test_search_and_empty_state(client):
    make_ref(client)
    found = client.get("/admin?q=Ada", auth=("admin", "secret"))
    assert "Ada Lovelace" in found.text
    missing = client.get("/admin?q=Nonexistent", auth=("admin", "secret"))
    assert "No applications here yet" in missing.text


def test_html_is_escaped_in_admin_view(client):
    ref = make_ref(client)
    with db.db() as conn:
        conn.execute(
            "UPDATE applications SET name = ? WHERE ref = ?",
            ('<script>alert("x")</script>', ref),
        )
    page = client.get(f"/admin/{ref}", auth=("admin", "secret"))
    assert "<script>alert(&#34;x&#34;)</script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_retry_endpoint_requeues_failed_notifications(client):
    ref = make_ref(client)
    application = db.get_application(ref)
    with db.db() as conn:
        conn.execute(
            "UPDATE outbox SET status = 'failed', attempts = 5, error = 'boom'"
            " WHERE application_id = ?",
            (application["id"],),
        )
    response = client.post(
        f"/admin/{ref}/retry",
        auth=("admin", "secret"),
        follow_redirects=False,
    )
    assert response.status_code == 303
    notifications = db.notifications_for(application["id"])
    assert all(note["status"] == "pending" for note in notifications)
    assert all(note["attempts"] == 0 for note in notifications)


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

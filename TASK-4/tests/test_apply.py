import re

from app import db
from conftest import application_data, form_token, submit


def ref_from(response) -> str:
    location = response.headers["location"]
    match = re.search(r"ref=(APP-[A-Z0-9]{6})", location)
    assert match, location
    return match.group(1)


def test_application_is_saved_and_confirmed(client):
    response = submit(client)
    assert response.status_code == 303
    ref = ref_from(response)

    with db.db() as conn:
        row = conn.execute("SELECT * FROM applications WHERE ref = ?", (ref,)).fetchone()
        assert row is not None
        assert row["email"] == "ada@example.com"
        assert row["email_norm"] == "ada@example.com"
        assert row["phone"] == "+1 (415) 555-0132"
        assert row["link"] == "https://linkedin.com/in/ada"
        assert row["status"] == "new"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", row["created_at"])
        assert row["created_at"].endswith("+00:00")

    thanks = client.get(f"/thanks?ref={ref}")
    assert thanks.status_code == 200
    assert ref in thanks.text
    assert "Application received" in thanks.text or "You're in" in thanks.text

    page = client.get("/admin", auth=("admin", "secret"))
    assert "Ada Lovelace" in page.text
    assert ref in page.text

    csv = client.get("/admin/export.csv", auth=("admin", "secret"))
    assert csv.status_code == 200
    assert "text/csv" in csv.headers["content-type"]
    assert "Ada Lovelace" in csv.text


def test_notifications_are_queued_with_application(client):
    response = submit(client)
    ref = ref_from(response)
    row = db.get_application(ref)
    notifications = db.notifications_for(row["id"])
    assert [note["kind"] for note in notifications] == [
        "candidate_email",
        "team_email",
        "slack",
    ]
    assert all(note["status"] == "pending" for note in notifications)
    assert "Ada" in notifications[0]["subject"]
    assert ref in notifications[1]["body"]
    assert ref in notifications[2]["body"]


def test_duplicate_email_is_not_stored_twice(client):
    first = submit(client)
    assert first.status_code == 303

    second = submit(client, data=application_data(email="ADA@Example.com "))
    assert second.status_code == 303
    assert second.headers["location"] == "/thanks?duplicate=1"

    with db.db() as conn:
        count = conn.execute("SELECT count(*) FROM applications").fetchone()[0]
    assert count == 1

    page = client.get("/thanks?duplicate=1")
    assert "already in" in page.text


def test_same_token_cannot_create_a_second_application(client):
    token = form_token(client)
    first = submit(client, token=token)
    assert first.status_code == 303
    second = submit(client, data=application_data(email="other@example.com"), token=token)
    assert second.status_code == 400
    assert "expired" in second.text

    with db.db() as conn:
        count = conn.execute("SELECT count(*) FROM applications").fetchone()[0]
    assert count == 1


def test_required_field_messages_are_friendly(client):
    token = form_token(client)
    response = client.post(
        "/apply",
        data={
            "token": token,
            "name": "",
            "email": "",
            "phone": "",
            "link": "",
            "current_role": "",
            "why_fit": "",
        },
        follow_redirects=False,
    )
    assert response.status_code == 422
    assert "Please tell us your name." in response.text
    assert "That email does not look right" in response.text
    assert "Please add a phone number" in response.text
    assert "Please add your LinkedIn" in response.text
    assert "Tell us what you do now" in response.text
    assert "Tell us a little more" in response.text
    assert 'value=""' in response.text

    with db.db() as conn:
        assert conn.execute("SELECT count(*) FROM applications").fetchone()[0] == 0


def test_bad_email_phone_and_link_are_rejected(client):
    token = form_token(client)
    response = client.post(
        "/apply",
        data=application_data(
            email="ada@example",
            phone="12ab",
            link="javascript:alert(1)",
        )
        | {"token": token},
        follow_redirects=False,
    )
    assert response.status_code == 422
    assert "That email does not look right" in response.text
    assert "Use digits" in response.text
    assert "full http or https link" in response.text


def test_short_why_fit_is_rejected_but_values_are_preserved(client):
    token = form_token(client)
    data = application_data(why_fit="I ship things.")
    data["token"] = token
    response = client.post("/apply", data=data, follow_redirects=False)
    assert response.status_code == 422
    assert "At least 30 characters" in response.text
    assert "I ship things." in response.text


def test_honeypot_submission_is_discarded(client):
    response = submit(client, data=application_data() | {"gotcha": "https://spam.example"})
    assert response.status_code == 303
    assert response.headers["location"] == "/thanks?spam=1"
    with db.db() as conn:
        assert conn.execute("SELECT count(*) FROM applications").fetchone()[0] == 0


def test_rate_limit_blocks_the_network(client, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "RATE_LIMIT_PER_HOUR", 2)
    assert submit(client, data=application_data(email="one@example.com")).status_code == 303
    assert submit(client, data=application_data(email="two@example.com")).status_code == 303
    blocked = submit(client, data=application_data(email="three@example.com"))
    assert blocked.status_code == 429
    assert "Too many applications" in blocked.text
    with db.db() as conn:
        assert conn.execute("SELECT count(*) FROM applications").fetchone()[0] == 2


def test_expired_form_token_is_rejected(client):
    token = form_token(client)
    with db.db() as conn:
        conn.execute(
            "UPDATE form_tokens SET created_at = datetime('now', '-10 hours') WHERE token = ?",
            (token,),
        )
    response = submit(client, token=token)
    assert response.status_code == 400
    assert "expired" in response.text


def test_duplicate_ref_is_impossible(client):
    first = ref_from(submit(client))
    second = ref_from(submit(client, data=application_data(email="second@example.com")))
    assert first != second
    assert first.startswith("APP-") and len(first) == 10

import smtplib

from app import db, notify
from conftest import application_data, submit


def last_application():
    with db.db() as conn:
        return conn.execute("SELECT * FROM applications ORDER BY id DESC LIMIT 1").fetchone()


def test_configured_email_and_slack_are_delivered(client, monkeypatch):
    sent = []

    monkeypatch.setattr(notify, "email_configured", lambda: True)
    monkeypatch.setattr(notify, "slack_configured", lambda: True)
    monkeypatch.setattr(
        notify, "_send_email", lambda to_addr, subject, body: sent.append(("email", to_addr, subject))
    )
    monkeypatch.setattr(notify, "_send_slack", lambda body: sent.append(("slack", body, "")))

    response = submit(client, data=application_data(email="notify@example.com"))
    assert response.status_code == 303

    notes = db.notifications_for(last_application()["id"])
    assert [note["status"] for note in notes] == ["sent", "sent", "sent"]
    assert len(sent) == 3
    assert sent[0][1] == "notify@example.com"
    assert "New application" in sent[1][2]
    assert "APP-" in sent[2][1]


def test_failed_delivery_is_retried_then_marked_failed(client, monkeypatch):
    def broken(*args, **kwargs):
        raise smtplib.SMTPException("smtp is down")

    monkeypatch.setattr(notify, "email_configured", lambda: True)
    monkeypatch.setattr(notify, "slack_configured", lambda: False)
    monkeypatch.setattr(notify, "_send_email", broken)

    submit(client, data=application_data(email="retry@example.com"))
    application = last_application()
    email_notes = [n for n in db.notifications_for(application["id"]) if n["kind"] != "slack"]
    assert email_notes[0]["attempts"] == 1
    assert email_notes[0]["status"] == "pending"

    for _ in range(4):
        notify.deliver_pending()

    email_notes = [n for n in db.notifications_for(application["id"]) if n["kind"] != "slack"]
    assert all(note["status"] == "failed" for note in email_notes)
    assert all(note["attempts"] == 5 for note in email_notes)


def test_candidate_email_contains_reference_and_next_steps(client):
    submit(client, data=application_data(email="body@example.com"))
    note = db.notifications_for(last_application()["id"])[0]
    assert "Ada" in note["subject"]
    assert "five working days" in note["body"]
    assert last_application()["ref"] in note["body"]

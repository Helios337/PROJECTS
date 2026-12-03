import html
import json
import logging
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

from . import config, db

logger = logging.getLogger("task2.notify")


def email_configured() -> bool:
    return bool(config.SMTP_HOST)


def slack_configured() -> bool:
    return bool(config.SLACK_WEBHOOK_URL)


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _candidate_bodies(fields: dict, app_url: str) -> tuple[str, str]:
    first_name = _one_line(fields["name"].split()[0])
    ref = fields["ref"]
    subject = f"We got your application, {first_name}"
    text = f"""Hi {first_name},

Thanks for applying to be our {config.ROLE_TITLE} at {config.COMPANY_NAME}. This landed with a real person, not a black hole.

What happens next:
1. We read your application within five working days.
2. If there is a fit, we book a 30 minute intro call.
3. After that comes a paid work sample based on a real problem.

Your reference: {ref}

If you want to add anything, reply to this email and it comes straight to us.

Talk soon,
Maya
Co-founder, {config.COMPANY_NAME}
{config.HIRING_EMAIL}
"""
    safe_first = html.escape(first_name)
    safe_role = html.escape(config.ROLE_TITLE)
    safe_company = html.escape(config.COMPANY_NAME)
    safe_ref = html.escape(ref)
    safe_email = html.escape(config.HIRING_EMAIL)
    body = f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#f5f1e8;color:#142018;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;">
<div style="max-width:560px;margin:0 auto;padding:32px 20px;">
  <div style="font-family:Georgia,serif;font-size:26px;font-weight:600;letter-spacing:-0.5px;padding-bottom:24px;">{safe_company}</div>
  <div style="background:#fbf9f3;border:1px solid #d8d2c4;border-radius:14px;padding:32px;">
    <p style="margin:0 0 16px;font-size:12px;letter-spacing:1.6px;text-transform:uppercase;color:#4d5a4f;">Application received</p>
    <h1 style="margin:0 0 16px;font-family:Georgia,serif;font-size:32px;line-height:1.1;font-weight:500;color:#142018;">Thanks, {safe_first}. We have it.</h1>
    <p style="margin:0 0 18px;font-size:16px;line-height:1.6;">You applied to be our {safe_role}. A real person will read it, not a scoring script.</p>
    <p style="margin:0 0 8px;font-size:16px;line-height:1.6;"><strong>What happens next</strong></p>
    <ol style="margin:0 0 20px;padding-left:20px;font-size:15px;line-height:1.7;">
      <li>We read your application within five working days.</li>
      <li>If there is a fit, we book a 30 minute intro call.</li>
      <li>Next is a paid work sample based on a real problem.</li>
    </ol>
    <p style="margin:0 0 6px;font-size:14px;color:#4d5a4f;">Your reference</p>
    <p style="margin:0 0 20px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:18px;font-weight:600;letter-spacing:0.5px;">{safe_ref}</p>
    <p style="margin:0;font-size:15px;line-height:1.6;">Want to add something? Reply to this email and it comes straight to us.</p>
  </div>
  <p style="margin:24px 4px 0;font-size:13px;line-height:1.6;color:#5c665c;">Maya<br>Co-founder, {safe_company}<br><a href="mailto:{safe_email}" style="color:#1e5b3f;">{safe_email}</a></p>
</div>
</body></html>"""
    return subject, text + "\n<!--html-->\n" + body


def _team_bodies(fields: dict, app_url: str) -> tuple[str, str]:
    ref = fields["ref"]
    subject = f"New application: {_one_line(fields['name'])} - {_one_line(fields['current_role'])}"
    link = f"{app_url}/admin/{ref}" if app_url else f"/admin/{ref}"
    text = f"""New application for {config.ROLE_TITLE}

Reference: {ref}
Name: {fields['name']}
Email: {fields['email']}
Phone: {fields['phone']}
Current role: {fields['current_role']}
Link: {fields['link']}
Resume: {fields.get('resume_name') or 'not uploaded'}

Why they are a fit:
{fields['why_fit']}

Review and change status: {link}
"""
    return subject, text


def _slack_body(fields: dict, app_url: str) -> str:
    link = f"{app_url}/admin/{fields['ref']}" if app_url else ""
    text = (
        f":seedling: *New application* for {config.ROLE_TITLE}\n"
        f"*{_one_line(fields['name'])}* - {_one_line(fields['current_role'])}\n"
        f"{fields['email']} · {fields['phone']}\n"
        f"{fields['why_fit'][:280]}{'...' if len(fields['why_fit']) > 280 else ''}"
    )
    if link:
        text += f"\n<{link}|Review in admin>"
    return json.dumps({"text": text})


def queue_notifications(
    conn, application_id: int, fields: dict, app_url: str
) -> None:
    subject, body = _candidate_bodies(fields, app_url)
    rows = [
        ("candidate_email", fields["email"], subject, body),
        ("team_email", config.HIRING_EMAIL, *_team_bodies(fields, app_url)),
        ("slack", "hiring", "New application", _slack_body(fields, app_url)),
    ]
    for kind, to_addr, subject, body in rows:
        conn.execute(
            "INSERT INTO outbox (application_id, kind, to_addr, subject, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (application_id, kind, to_addr, subject, body, db.now()),
        )


def _send_email(to_addr: str, subject: str, body: str) -> None:
    text, _, html_body = body.partition("\n<!--html-->\n")
    message = EmailMessage()
    message["From"] = config.SMTP_FROM
    message["To"] = to_addr
    message["Reply-To"] = config.HIRING_EMAIL
    message["Subject"] = subject
    message.set_content(text)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    if config.SMTP_SSL:
        server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
    else:
        server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
    try:
        server.ehlo()
        if config.SMTP_STARTTLS and not config.SMTP_SSL:
            server.starttls()
            server.ehlo()
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def _send_slack(body: str) -> None:
    payload = body.encode()
    request = urllib.request.Request(
        config.SLACK_WEBHOOK_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status >= 300:
            raise RuntimeError(f"Slack returned {response.status}")


def deliver_pending(limit: int = 25) -> None:
    rows = db.pending_notifications(limit)
    if not rows:
        return
    for row in rows:
        is_email = row["kind"] in {"candidate_email", "team_email"}
        is_slack = row["kind"] == "slack"
        if is_email and not email_configured():
            logger.info("SMTP not configured, leaving notification %s queued", row["id"])
            continue
        if is_slack and not slack_configured():
            logger.info("Slack not configured, leaving notification %s queued", row["id"])
            continue
        try:
            if is_email:
                _send_email(row["to_addr"], row["subject"], row["body"])
            elif is_slack:
                _send_slack(row["body"])
            else:
                raise RuntimeError(f"Unknown notification kind {row['kind']}")
            db.mark_sent(row["id"])
            logger.info("Sent notification %s (%s)", row["id"], row["kind"])
        except (smtplib.SMTPException, OSError, urllib.error.URLError, RuntimeError) as exc:
            final = row["attempts"] + 1 >= 5
            db.mark_failed(row["id"], f"{type(exc).__name__}: {exc}", final)
            logger.warning("Notification %s failed: %s", row["id"], exc)

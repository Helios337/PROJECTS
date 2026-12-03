# Alder hiring page

A public landing page and application flow for the **AI Native Innovator** role at Alder, a fictional AI-native studio.
The page explains the role, collects applications with a resume upload, stores every submission in SQLite, and gives the hiring team an admin view, CSV export, email notifications and a Slack alert.

## Live demo

- Landing page: https://alder-hiring-live.malleable-gas.workers.dev
- Admin: https://alder-hiring-live.malleable-gas.workers.dev/admin (username `admin`, password `alder-demo`)

The live URL is an anonymous, time-limited Cloudflare Workers preview.
It proxies to this machine through a Cloudflare tunnel and stores submissions in the app database at `data/task2.db`.
The preview expires about an hour after creation.
For a permanent URL, deploy the included Docker image or Render blueprint.
Change the demo password before using this with real candidates.

## Screenshots

| Landing page | Application form |
| --- | --- |
| ![Landing page](docs/hero-desktop.png) | ![Application form](docs/section-apply.png) |

| Thank-you state | Admin view |
| --- | --- |
| ![Thank-you page](docs/thanks-desktop.png) | ![Admin list](docs/admin-desktop.png) |

| Mobile landing page | Mobile form |
| --- | --- |
| ![Mobile landing page](docs/hero-mobile.png) | ![Mobile form](docs/section-apply-mobile.png) |

## Requirements

| Requirement | Where it lives |
| --- | --- |
| Clear pitch: role, audience, work, why it matters | `app/templates/index.html`: hero, role, five duties, who it is for, the deal, process and FAQ |
| Interest form with name, email, phone, link, current role, why fit | Same template, `#apply` section |
| Resume upload | PDF, DOC or DOCX, checked by extension, size and file signature, stored outside the public static path |
| Validation with friendly messages | `app/validation.py`, mirrored in `app/static/site.js` for instant feedback |
| Data storage with timestamp | SQLite table `applications`, UTC ISO timestamp, visible at `/admin`, exportable as CSV |
| Confirmation | `/thanks?ref=APP-...` with reference and next steps |
| Responsive and live | Mobile-first CSS, tested at 390 px and 1440 px, running at the demo URL above |
| No lost or duplicate submissions | Single transaction for application plus notifications, unique normalized email, per-render form token, idempotent double-submit behavior |
| Auto-reply and team alert | `outbox` table plus SMTP and Slack delivery in `app/notify.py`, retried on startup and after each submission |
| Spam protection | Honeypot field, minimum fill time, per-IP rate limit, optional Cloudflare Turnstile |
| Admin view | `/admin`, `/admin/APP-...`, status changes, search, filters, resume preview, CSV export |
| Basic analytics | First-party `view` and `start` events, funnel and conversion in `/admin` |

## Quick start

```bash
cd TASK-4
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
# edit .env: set SECRET_KEY, ADMIN_PASSWORD and HIRING_EMAIL
.venv/bin/python -m uvicorn app.main:app --reload --port 8022
```

Open http://localhost:8022.
The admin is at http://localhost:8022/admin with the credentials from `.env`.

If the folder is `TASK-2` in your copy, the commands are identical.
The project was moved from `TASK-2` to `TASK-4` by the local task runner during the build.

## Configuration

Copy `.env.example` to `.env`.
The important values:

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Hashes IP addresses for rate limiting and analytics. Change it. |
| `ADMIN_USER`, `ADMIN_PASSWORD` | HTTP Basic auth for `/admin`. Change both before going live. |
| `HIRING_EMAIL` | Team inbox for alerts and the public contact link. |
| `APP_URL` | Public origin for links in email. Leave blank to derive it from the request. |
| `DB_PATH`, `UPLOAD_DIR` | SQLite file and resume storage. Point these at a persistent disk in production. |
| `SMTP_*` | Optional outbound email. Without `SMTP_HOST`, messages stay queued in the database. |
| `SLACK_WEBHOOK_URL` | Optional incoming webhook for the hiring channel. |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | Optional Cloudflare Turnstile. The form works without it. |

## Admin

`/admin` lists applications with counts, a 30-day funnel, notification health, search and status filters.
`/admin/APP-...` shows the full answer, contact details, resume, notification status and quick actions.
Status can be `new`, `shortlisted`, `interview` or `passed`.
`/admin/export.csv` exports everything currently listed, with spreadsheet formula injection escaped.

## Data and reliability

A submission is one SQLite transaction: the application row, the three notification rows and the form token update commit together.
The candidate is redirected to the thank-you page only after the commit succeeds.
If the database write fails, the page shows an error and keeps the typed values instead of pretending the application was saved.
If email or Slack is down, the submission is already stored and the notification stays queued for a retry.
A normalized email address has a unique index, so the same person cannot create two rows, even with different casing or a double click.
Each rendered form gets a one-time token, so replaying an old form cannot create a second application with a different email.
SQLite runs in WAL mode with a 15 second busy timeout.

The trade-off is that SQLite and local resume storage assume one app instance.
For a multi-instance deployment, move applications to Postgres and resumes to object storage.
The database and resume directory are the only stateful paths, which keeps that migration small.

## Email and Slack

Email uses SMTP, so it works with any provider.
The candidate auto-reply contains the reference, the next steps and a reply-to address.
The team alert contains the full application and a link to the admin record.
Slack receives a short message with a link to the admin record.

Notifications are rows in the `outbox` table.
They are attempted after each submission and on app startup.
Failed notifications retry up to five times, then show as failed in the admin detail with a retry button.
Nothing personal is sent to a third-party tracking service.

## Spam protection

- A hidden honeypot field that humans never see.
- A minimum of two seconds between loading the form and submitting it.
- A per-IP limit of eight submissions per hour, stored as a salted hash rather than a raw IP.
- Optional Cloudflare Turnstile, enabled by setting both keys.
- Strict length limits on every text field.
- Resumes are checked for magic bytes, not only the file extension.

Rate limiting is stored in SQLite so it survives restarts.
It is per app instance, not a distributed limiter.

## Analytics

The page sends a `view` event once and a `start` event on the first form interaction.
Successful submissions are recorded server-side, so the funnel does not depend on the last beacon.
`/admin` shows page views, form starts, applications, unique visitors and visitor-to-applicant conversion for the last 30 days.
No cookies, no third-party scripts, no fingerprinting.

## Deploy

### Render

1. Push this folder to a GitHub repository.
2. Create a Render Blueprint from `render.yaml`.
3. Set `HIRING_EMAIL`, the SMTP values, the Slack webhook and any Turnstile keys in the Render dashboard.
4. Copy the generated `ADMIN_PASSWORD` from the dashboard before sharing the URL.
5. Set `APP_URL` to the final public URL.

The blueprint uses a 1 GB persistent disk at `/data` and stores SQLite plus resumes there.
Use the Starter plan or higher, because Render Free does not support persistent disks.

### Docker anywhere

```bash
docker build -t alder-hiring .
docker run -d \
  -p 8000:8000 \
  -v alder-data:/data \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e ADMIN_PASSWORD="$(openssl rand -base64 24)" \
  -e HIRING_EMAIL="hiring@your-domain.example" \
  -e APP_URL="https://hiring.your-domain.example" \
  alder-hiring
```

Put it behind a TLS proxy or a platform load balancer.
The app already trusts proxy headers for the public origin.

### Any VPS

Use the Docker command above, or run `uvicorn` under systemd with `DB_PATH` and `UPLOAD_DIR` on a persistent volume.

## Tests

```bash
.venv/bin/pytest
```

The suite covers validation, duplicate prevention, token replay, rate limiting, honeypot behavior, resume type and signature checks, admin auth, status changes, CSV injection, HTML escaping, analytics and notification retries.

## Project layout

```
TASK-4/
  app/
    main.py          routes, auth, form handling, admin
    db.py            schema, queries, transactions
    validation.py    field and resume validation
    notify.py        outbox, SMTP and Slack delivery
    templates/       landing, thanks and admin pages
    static/          CSS, JS, self-hosted fonts, favicon
  tests/             pytest suite
  data/              SQLite and resumes, ignored by git
  docs/              screenshots
  Dockerfile
  render.yaml
```

## Limitations

- The demo URL is a tunnel from a laptop and expires. Use Render or Docker for something permanent.
- SQLite and local uploads are correct for this scale, but not for horizontal scaling.
- Resumes are validated but not virus-scanned. Put an object-store scanner in front of them if this goes to a high-risk audience.
- Email and Slack are queued by default until real credentials are supplied.
- The public form is protected by basic anti-spam measures, not a managed bot-detection service unless Turnstile is enabled.

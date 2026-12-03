import asyncio
import csv
import hashlib
import io
import json
import logging
import secrets
import sqlite3
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, db, notify
from .validation import normalize_email, validate_application, validate_resume

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("task2.web")

BASE_DIR = Path(__file__).resolve().parent
security = HTTPBasic()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if config.ADMIN_PASSWORD == "admin":
        logger.warning("ADMIN_PASSWORD is still the default. Change it before going live.")
    await asyncio.to_thread(notify.deliver_pending)
    yield


app = FastAPI(title="Alder hiring", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["dt"] = lambda value: (value or "").replace("T", " ")[:16] + (
    " UTC" if value else ""
)
templates.env.filters["label"] = lambda value: str(value or "").replace("_", " ").title()


def filesize(value) -> str:
    if not value:
        return "0 B"
    value = int(value)
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value / (1024 * 1024):.1f} MB"


templates.env.filters["filesize"] = filesize
templates.env.globals.update(
    company=config.COMPANY_NAME,
    role_title=config.ROLE_TITLE,
    hiring_email=config.HIRING_EMAIL,
    statuses=db.STATUSES,
    year=datetime.now(timezone.utc).year,
    asset_version="20261203-1",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://challenges.cloudflare.com; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self' https://challenges.cloudflare.com; "
        "frame-src https://challenges.cloudflare.com; "
        "base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=300"
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    if proto == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ------------------------------------------------------------------ helpers


def base_url(request: Request) -> str:
    if config.APP_URL:
        return config.APP_URL
    scheme = (
        request.headers.get("x-public-proto", "").strip()
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    )
    host = (
        request.headers.get("x-public-host", "").strip()
        or request.headers.get("x-forwarded-host", "").split(",")[0].strip()
        or request.headers.get("host")
        or request.url.netloc
    )
    return f"{scheme or request.url.scheme}://{host}"


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return (
        request.headers.get("cf-connecting-ip", "").strip()
        or forwarded.split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )


def ip_hash(request: Request) -> str:
    digest = hashlib.sha256(f"{config.SECRET_KEY}:{client_ip(request)}".encode()).hexdigest()
    return digest[:32]


def new_form_token() -> str:
    token = secrets.token_urlsafe(32)
    db.create_form_token(token)
    return token


def render_landing(
    request: Request,
    token: str,
    form: dict | None = None,
    errors: dict | None = None,
    notice: str | None = None,
    status_code: int = 200,
):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "token": token,
            "form": form or {},
            "errors": errors or {},
            "notice": notice,
            "turnstile_site_key": config.TURNSTILE_SITE_KEY,
            "email_ready": notify.email_configured(),
        },
        status_code=status_code,
    )


def verify_turnstile(response_token: str, request: Request) -> bool:
    if not config.TURNSTILE_SECRET_KEY:
        return True
    if not response_token:
        return False
    payload = urllib.parse.urlencode(
        {
            "secret": config.TURNSTILE_SECRET_KEY,
            "response": response_token,
            "remoteip": client_ip(request),
        }
    ).encode()
    try:
        with urllib.request.urlopen(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data=payload,
            timeout=10,
        ) as response:
            return bool(json.loads(response.read()).get("success"))
    except Exception as exc:
        logger.warning("Turnstile verification failed: %s", exc)
        return False


def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username, config.ADMIN_USER)
    password_ok = secrets.compare_digest(credentials.password, config.ADMIN_PASSWORD)
    if not (user_ok and password_ok):
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def admin_origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    hosts = {
        request.headers.get("host", "").strip(),
        request.headers.get("x-forwarded-host", "").split(",")[0].strip(),
        request.headers.get("x-public-host", "").strip(),
    }
    logger.debug(
        "Origin check: origin=%s host=%s forwarded=%s public=%s",
        origin,
        request.headers.get("host"),
        request.headers.get("x-forwarded-host"),
        request.headers.get("x-public-host"),
    )
    return urlparse(origin).netloc in hosts


def safe_cell(value) -> str:
    text = "" if value is None else str(value)
    if text[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + text
    return text


# ------------------------------------------------------------------ public


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return render_landing(request, new_form_token())


@app.post("/apply")
async def apply(
    request: Request,
    background_tasks: BackgroundTasks,
    name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    link: str = Form(""),
    current_role: str = Form(""),
    why_fit: str = Form(""),
    token: str = Form(""),
    gotcha: str = Form(""),
    cf_turnstile_response: str = Form("", alias="cf-turnstile-response"),
    resume: UploadFile | None = File(None),
):
    form = {
        "name": name,
        "email": email,
        "phone": phone,
        "link": link,
        "current_role": current_role,
        "why_fit": why_fit,
    }
    row = db.get_form_token(token) if token else None
    if not row or row["used_at"]:
        return render_landing(
            request,
            new_form_token(),
            form=form,
            notice="That form had expired. We saved what you typed, please send it again.",
            status_code=400,
        )
    created = datetime.fromisoformat(row["created_at"])
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > timedelta(hours=config.FORM_TOKEN_TTL_HOURS):
        return render_landing(
            request,
            new_form_token(),
            form=form,
            notice="That form had expired. We saved what you typed, please send it again.",
            status_code=400,
        )

    hashed_ip = ip_hash(request)
    db.record_attempt(hashed_ip)
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    if db.count_attempts(hashed_ip, since) > config.RATE_LIMIT_PER_HOUR:
        return render_landing(
            request,
            token,
            form=form,
            notice="Too many applications from this network in the last hour. Please try again later.",
            status_code=429,
        )

    elapsed = (datetime.now(timezone.utc) - created).total_seconds()
    if gotcha.strip() or elapsed < config.MIN_FILL_SECONDS:
        db.use_form_token(token)
        logger.info("Spam-shaped submission rejected from %s", hashed_ip)
        return RedirectResponse("/thanks?spam=1", status_code=303)

    if not verify_turnstile(cf_turnstile_response, request):
        return render_landing(
            request,
            token,
            form=form,
            errors={"form": "Please complete the quick verification and try again."},
            status_code=422,
        )

    cleaned, errors = validate_application(form)
    resume_bytes = b""
    resume_name = ""
    resume_suffix = ""
    if resume and resume.filename:
        resume_bytes = await resume.read(config.MAX_UPLOAD_BYTES + 1)
        resume_name, resume_error = validate_resume(resume.filename, resume_bytes)
        if resume_error:
            errors["resume"] = resume_error
        resume_suffix = Path(resume_name).suffix.lower()

    if errors:
        return render_landing(request, token, form=form, errors=errors, status_code=422)

    existing = db.find_by_email(cleaned["email_norm"])
    if existing:
        db.use_form_token(token)
        return RedirectResponse("/thanks?duplicate=1", status_code=303)

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    saved_path: Path | None = None
    try:
        with db.db() as conn:
            ref = db.new_ref(conn)
            if resume_name:
                saved_path = config.UPLOAD_DIR / f"{ref}{resume_suffix}"
                saved_path.write_bytes(resume_bytes)
            cleaned.update(
                {
                    "ref": ref,
                    "resume_path": saved_path.name if saved_path else None,
                    "resume_name": resume_name or None,
                    "resume_size": len(resume_bytes) if resume_name else None,
                    "ip_hash": hashed_ip,
                    "user_agent": request.headers.get("user-agent", "")[:300],
                }
            )
            application_id = db.insert_application(conn, ref, cleaned)
            notify.queue_notifications(conn, application_id, cleaned, base_url(request))
            conn.execute(
                "UPDATE form_tokens SET used_at = ? WHERE token = ?",
                (db.now(), token),
            )
    except sqlite3.IntegrityError:
        if saved_path and saved_path.exists():
            saved_path.unlink(missing_ok=True)
        db.use_form_token(token)
        return RedirectResponse("/thanks?duplicate=1", status_code=303)
    except Exception:
        if saved_path and saved_path.exists():
            saved_path.unlink(missing_ok=True)
        logger.exception("Could not save application")
        return render_landing(
            request,
            token,
            form=form,
            notice="Something went wrong on our end, so your application was not saved. Please try again.",
            status_code=500,
        )

    db.record_event("submitted", hashed_ip)
    background_tasks.add_task(notify.deliver_pending)
    logger.info("Application %s saved", ref)
    return RedirectResponse(f"/thanks?ref={ref}", status_code=303)


@app.get("/thanks", response_class=HTMLResponse)
def thanks(request: Request, ref: str = "", duplicate: str = "", spam: str = ""):
    application = db.get_application(ref) if ref else None
    if duplicate:
        state = "duplicate"
    elif application:
        state = "success"
    else:
        state = "generic"
    return templates.TemplateResponse(
        request,
        "thanks.html",
        {
            "state": state,
            "ref": application["ref"] if application else "",
            "email_ready": notify.email_configured(),
        },
    )


@app.post("/api/event")
async def analytics_event(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return Response(status_code=204)
    kind = payload.get("kind") if isinstance(payload, dict) else None
    if kind not in {"view", "start"}:
        return Response(status_code=204)
    db.record_event(kind, ip_hash(request))
    return Response(status_code=204)


@app.get("/healthz")
def healthz():
    with db.db() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok"}


# ------------------------------------------------------------------ admin


@app.get("/admin", response_class=HTMLResponse)
def admin_list(
    request: Request,
    q: str = "",
    status: str = "",
    _: str = Depends(require_admin),
):
    applications = db.list_applications(q, status)
    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "applications": applications,
            "stats": db.admin_stats(),
            "q": q,
            "status": status if status in db.STATUSES else "",
            "email_ready": notify.email_configured(),
            "slack_ready": notify.slack_configured(),
        },
    )


@app.get("/admin/export.csv")
def admin_export(_: str = Depends(require_admin)):
    applications = db.list_applications(None, None, limit=None)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Reference",
            "Received (UTC)",
            "Status",
            "Name",
            "Email",
            "Phone",
            "Current role",
            "Link",
            "Why they are a fit",
            "Resume file",
        ]
    )
    for row in applications:
        writer.writerow(
            [
                safe_cell(row["ref"]),
                safe_cell(row["created_at"]),
                safe_cell(row["status"]),
                safe_cell(row["name"]),
                safe_cell(row["email"]),
                safe_cell(row["phone"]),
                safe_cell(row["current_role"]),
                safe_cell(row["link"]),
                safe_cell(row["why_fit"]),
                safe_cell(row["resume_name"] or ""),
            ]
        )
    filename = f"alder-applications-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/admin/{ref}", response_class=HTMLResponse)
def admin_detail(request: Request, ref: str, _: str = Depends(require_admin)):
    application = db.get_application(ref)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    return templates.TemplateResponse(
        request,
        "admin_detail.html",
        {
            "application": application,
            "notifications": db.notifications_for(application["id"]),
            "email_ready": notify.email_configured(),
            "slack_ready": notify.slack_configured(),
        },
    )


@app.get("/admin/{ref}/resume")
def admin_resume(ref: str, _: str = Depends(require_admin)):
    application = db.get_application(ref)
    if not application or not application["resume_path"]:
        raise HTTPException(status_code=404, detail="Resume not found")
    upload_dir = config.UPLOAD_DIR.resolve()
    path = (upload_dir / application["resume_path"]).resolve()
    if upload_dir not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Resume not found")
    media_types = {
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    return FileResponse(
        path,
        media_type=media_types.get(path.suffix.lower(), "application/octet-stream"),
        filename=application["resume_name"] or path.name,
        headers={"Content-Disposition": f'inline; filename="{application["resume_name"] or path.name}"'},
    )


@app.post("/admin/{ref}/status")
def admin_status(
    request: Request,
    ref: str,
    status: str = Form(...),
    _: str = Depends(require_admin),
):
    if not admin_origin_ok(request):
        raise HTTPException(status_code=403, detail="Cross-origin request blocked")
    if not db.set_status(ref, status):
        raise HTTPException(status_code=400, detail="Unknown application or status")
    return RedirectResponse(f"/admin/{ref}", status_code=303)


@app.post("/admin/{ref}/retry")
def admin_retry(
    request: Request,
    background_tasks: BackgroundTasks,
    ref: str,
    _: str = Depends(require_admin),
):
    if not admin_origin_ok(request):
        raise HTTPException(status_code=403, detail="Cross-origin request blocked")
    application = db.get_application(ref)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    db.reset_failed_notifications(application["id"])
    background_tasks.add_task(notify.deliver_pending)
    return RedirectResponse(f"/admin/{ref}", status_code=303)

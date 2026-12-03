"""The desk: a small chat page over the Livemint archive."""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

from . import config, db
from .answer import respond
from .retrieve import load_archive

BASE_DIR = Path(__file__).resolve().parent
_ID = re.compile(r"^[A-Za-z0-9_-]{16,80}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_COMPANY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &.'-]{0,59}$")
_HITS: dict[str, list[float]] = {}
_LOCK = threading.Lock()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    _app.state.archive = load_archive()
    yield


app = FastAPI(title="The Desk", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_body(_request: Request, _exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": "Check the question, dates, and company filter."},
    )


class ChatIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    conversation_id: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    company: str | None = None

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        value = value.strip()
        if "\x00" in value or len(value) < 2 or len(value) > 500:
            raise ValueError("question")
        return value

    @field_validator("conversation_id")
    @classmethod
    def clean_id(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _ID.match(value):
            raise ValueError("conversation")
        return value

    @field_validator("date_from", "date_to")
    @classmethod
    def clean_date(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _DATE.match(value):
            raise ValueError("date")
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("date") from exc
        return value

    @field_validator("company")
    @classmethod
    def clean_company(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not _COMPANY.match(value):
            raise ValueError("company")
        return value

    def dates_in_order(self) -> bool:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            return False
        return True


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/api/stats")
def stats():
    payload = db.stats()
    payload["indexed"] = app.state.archive is not None and app.state.archive.n > 0
    return payload


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):
    if _limited(_client_ip(request)):
        return JSONResponse(status_code=429, content={"detail": "Too many questions. Wait a minute."})
    if not body.dates_in_order():
        return JSONResponse(
            status_code=422,
            content={"detail": "Check the question, dates, and company filter."},
        )
    conversation_id = body.conversation_id or secrets.token_urlsafe(18)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.ensure_conversation(conversation_id, now)
    history = _history(conversation_id)
    result = respond(
        getattr(app.state, "archive", None),
        body.question,
        history=history,
        date_from=body.date_from,
        date_to=body.date_to,
        company=body.company,
    )
    db.save_message(conversation_id, "user", body.question, "[]", now)
    db.save_message(
        conversation_id,
        "assistant",
        result["answer"],
        json.dumps(result["citations"], ensure_ascii=False),
        now,
    )
    return {"conversation_id": conversation_id, **result}


def _history(conversation_id: str) -> list[dict]:
    rows = []
    for row in db.recent_messages(conversation_id, limit=8):
        titles = []
        if row["role"] == "assistant":
            try:
                citations = json.loads(row["citations"] or "[]")
            except ValueError:
                citations = []
            if isinstance(citations, list):
                titles = [item.get("title", "") for item in citations if isinstance(item, dict)]
        rows.append({"role": row["role"], "content": row["content"], "titles": titles})
    return rows


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "local"


def _limited(ip: str) -> bool:
    if not config.rate_limit_enabled():
        return False
    now = time.monotonic()
    with _LOCK:
        recent = [stamp for stamp in _HITS.get(ip, []) if now - stamp < 60]
        if len(recent) >= 30:
            _HITS[ip] = recent
            return True
        recent.append(now)
        _HITS[ip] = recent
        return False

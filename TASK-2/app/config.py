import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


COMPANY_NAME = "Alder"
ROLE_TITLE = "AI Native Innovator"
HIRING_EMAIL = os.getenv("HIRING_EMAIL", "hiring@alder.example")

DB_PATH = _path(os.getenv("DB_PATH", "data/task2.db"))
UPLOAD_DIR = _path(os.getenv("UPLOAD_DIR", "data/uploads"))

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")

APP_URL = os.getenv("APP_URL", "").rstrip("/")

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "Alder Hiring <hiring@alder.example>")
SMTP_STARTTLS = _bool(os.getenv("SMTP_STARTTLS"), True)
SMTP_SSL = _bool(os.getenv("SMTP_SSL"), False)

SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")

TURNSTILE_SITE_KEY = os.getenv("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}
FORM_TOKEN_TTL_HOURS = 6
RATE_LIMIT_PER_HOUR = 8
MIN_FILL_SECONDS = 2

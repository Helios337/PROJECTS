import re
from pathlib import Path
from urllib.parse import urlparse

from . import config

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_CHARS_RE = re.compile(r"^\+?[0-9\s().-]+$")
ALLOWED_PHONE_DIGITS = (7, 15)

LIMITS = {
    "name": (2, 80),
    "email": (5, 254),
    "current_role": (2, 120),
    "why_fit": (30, 2000),
    "link": (4, 500),
}

FRIENDLY = {
    "name": "Please tell us your name.",
    "email": "That email does not look right. Check for a typo.",
    "phone": "Please add a phone number we can reach you on, including the area code.",
    "link": "Please add your LinkedIn or a portfolio link.",
    "current_role": "Tell us what you do now. A short title is fine.",
    "why_fit": "Tell us a little more, at least a sentence or two.",
}


def normalize_email(value: str) -> str:
    return value.strip().lower()


def valid_email(value: str) -> bool:
    if not EMAIL_RE.fullmatch(value):
        return False
    local, _, domain = value.partition("@")
    return bool(local) and "." in domain and not domain.startswith(".")


def normalize_phone(value: str) -> tuple[str, str | None]:
    value = value.strip()
    if not value:
        return value, FRIENDLY["phone"]
    if len(value) > 30 or not PHONE_CHARS_RE.fullmatch(value):
        return value, "Use digits, spaces, brackets, dots or dashes for your phone number."
    digits = re.sub(r"\D", "", value)
    if not (ALLOWED_PHONE_DIGITS[0] <= len(digits) <= ALLOWED_PHONE_DIGITS[1]):
        return value, "That phone number looks incomplete. Include the country and area code."
    if value.count("+") > 1 or ("+" in value and not value.startswith("+")):
        return value, "The plus sign can only go at the start of a phone number."
    return value, None


def normalize_link(value: str) -> tuple[str, str | None]:
    value = value.strip()
    if not value:
        return value, FRIENDLY["link"]
    if len(value) > LIMITS["link"][1] or any(char.isspace() for char in value):
        return value, "Please add a single link without spaces."
    if "://" not in value:
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
            return value, "Please use a full http or https link."
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return value, "Please use a full http or https link."
    host = parsed.netloc.lower()
    if "." not in host and host != "localhost":
        return value, "That link is missing a domain. Try linkedin.com/in/your-name."
    return value, None


def clean(value: str | None) -> str:
    return (value or "").strip()


def validate_application(data: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    cleaned = {
        "name": clean(data.get("name")),
        "email": clean(data.get("email")),
        "phone": clean(data.get("phone")),
        "link": clean(data.get("link")),
        "current_role": clean(data.get("current_role")),
        "why_fit": clean(data.get("why_fit")),
    }
    errors: dict[str, str] = {}

    low, high = LIMITS["name"]
    if not cleaned["name"]:
        errors["name"] = FRIENDLY["name"]
    elif not (low <= len(cleaned["name"]) <= high):
        errors["name"] = f"Your name should be between {low} and {high} characters."

    cleaned["email_norm"] = normalize_email(cleaned["email"])
    if not cleaned["email"]:
        errors["email"] = FRIENDLY["email"]
    elif len(cleaned["email"]) > LIMITS["email"][1] or not valid_email(cleaned["email"]):
        errors["email"] = FRIENDLY["email"]

    phone, phone_error = normalize_phone(cleaned["phone"])
    cleaned["phone"] = phone
    if phone_error:
        errors["phone"] = phone_error

    link, link_error = normalize_link(cleaned["link"])
    cleaned["link"] = link
    if link_error:
        errors["link"] = link_error

    low, high = LIMITS["current_role"]
    if not cleaned["current_role"]:
        errors["current_role"] = FRIENDLY["current_role"]
    elif not (low <= len(cleaned["current_role"]) <= high):
        errors["current_role"] = f"Keep this under {high} characters."

    low, high = LIMITS["why_fit"]
    if not cleaned["why_fit"]:
        errors["why_fit"] = FRIENDLY["why_fit"]
    elif len(cleaned["why_fit"]) < low:
        errors["why_fit"] = f"A little more detail, please. At least {low} characters."
    elif len(cleaned["why_fit"]) > high:
        errors["why_fit"] = f"Please keep this under {high:,} characters."

    return cleaned, errors


def safe_resume_name(filename: str) -> str:
    name = Path(filename or "resume").name
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")
    return (name or "resume")[:180]


def validate_resume(filename: str, content: bytes) -> tuple[str, str | None]:
    safe_name = safe_resume_name(filename)
    suffix = Path(safe_name).suffix.lower()
    if suffix not in config.RESUME_EXTENSIONS:
        return safe_name, "Please upload a PDF, DOC or DOCX file."
    if not content:
        return safe_name, "That file looks empty. Please try another one."
    if len(content) > config.MAX_UPLOAD_BYTES:
        return safe_name, "That file is over 5 MB. Please upload a smaller version."
    signatures = {
        ".pdf": b"%PDF",
        ".docx": b"PK\x03\x04",
        ".doc": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    }
    if not content.startswith(signatures[suffix]):
        return safe_name, "That file does not look like a real PDF or Word document."
    return safe_name, None

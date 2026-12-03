"""Paths and crawl settings. Environment wins over the defaults."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

USER_AGENT = (
    "IndiaFinanceRAG/1.0 (personal research archive; single-threaded; "
    "respects robots.txt; contact: local-research)"
)
SOURCE_HOST = "www.livemint.com"
LISTING_URL = "https://www.livemint.com/api/cms/page"
STORY_URL = "https://www.livemint.com/api/cms/story/v2/{story_id}"
ROBOTS_URL = "https://www.livemint.com/robots.txt"

# Financial sections only. Round-robin so the file is not all stock tips.
SECTIONS = (
    "/market/stock-market-news",
    "/companies/news",
    "/economy",
    "/market/ipo",
    "/industry/banking",
    "/money/personal-finance",
    "/companies/company-results",
    "/market/commodities",
    "/mutual-fund/mf-news",
    "/industry/energy",
    "/budget/news",
    "/insurance/news",
)

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_SIZE = 900
CHUNK_OVERLAP = 140
MIN_ARTICLE_CHARS = 400
TARGET_ARTICLES = 500
SCRAPE_DELAY = 1.25
MAX_PAGES_PER_SECTION = 30
MAX_HTTP_REQUESTS = 400


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH", str(ROOT / "data" / "archive.db")))


def embedder_kind() -> str:
    return os.environ.get("EMBEDDER", "fastembed").strip().lower()


def scrape_delay() -> float:
    raw = os.environ.get("SCRAPE_DELAY", str(SCRAPE_DELAY))
    try:
        return max(1.0, float(raw))
    except ValueError:
        return SCRAPE_DELAY


def openrouter_key() -> str:
    return os.environ.get("OPENROUTER_API_KEY", "").strip()


def openrouter_base() -> str:
    return os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")


def openrouter_model() -> str:
    return os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip()


def rate_limit_enabled() -> bool:
    return os.environ.get("RATE_LIMIT", "1") != "0"

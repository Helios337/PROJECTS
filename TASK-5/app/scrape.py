"""Polite Livemint collector.

Uses the same public CMS listing the website renders, after checking robots.txt.
One listing page carries about ten full articles, so five hundred stories are a
few dozen requests, not five hundred document downloads. A single thread waits
at least 1.25 seconds between calls and backs off on 429 and 5xx.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from . import config, db
from .text import article_plain_text, find_topics, html_to_text, path_allowed, topic_blob

SKIP_AUTHORS = ("brand studio", "sponsored", "ht brand")


def collect(target: int = config.TARGET_ARTICLES) -> int:
    db.init_db()
    already = db.article_count()
    if already >= target:
        print(f"Archive already has {already} articles. Nothing to collect.", flush=True)
        return already

    source_ids, urls, hashes = db.known_keys()
    counts = {
        "added": already,
        "duplicate": 0,
        "premium": 0,
        "sponsored": 0,
        "short": 0,
        "path": 0,
        "robots": 0,
        "incomplete": 0,
        "requests": 0,
    }
    pages = {section: 1 for section in config.SECTIONS}
    stalls = {section: 0 for section in config.SECTIONS}
    started = time.monotonic()
    print("Reading robots.txt", flush=True)

    with httpx.Client(
        headers={
            "User-Agent": config.USER_AGENT,
            "Accept": "application/json",
            "Accept-Language": "en",
        },
        timeout=30,
        follow_redirects=True,
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
    ) as client:
        robots = _load_robots(client, counts)
        delay = max(config.scrape_delay(), robots.crawl_delay(config.USER_AGENT) or 0)
        if not robots.can_fetch(config.USER_AGENT, config.LISTING_URL):
            raise SystemExit("robots.txt disallows the Livemint listing API. Stopping.")
        print(f"Crawl delay {delay:.2f}s. Collecting up to {target} articles.", flush=True)
        last_request = time.monotonic()
        while counts["added"] < target and counts["requests"] < config.MAX_HTTP_REQUESTS:
            progressed = False
            active = [section for section in config.SECTIONS if stalls[section] < 2]
            if not active:
                break
            for section in active:
                if counts["added"] >= target or counts["requests"] >= config.MAX_HTTP_REQUESTS:
                    break
                if pages[section] > config.MAX_PAGES_PER_SECTION:
                    stalls[section] = 2
                    continue
                payload = _get_json(
                    client,
                    config.LISTING_URL,
                    {"url": section, "page": pages[section]},
                    delay,
                    last_request,
                    counts,
                )
                last_request = time.monotonic()
                pages[section] += 1
                items = (payload or {}).get("content") or []
                if not items:
                    stalls[section] += 1
                    continue
                fresh = 0
                for item in items:
                    if counts["added"] >= target:
                        break
                    if not isinstance(item, dict):
                        counts["short"] += 1
                        continue
                    article, reason = parse_article(item)
                    story_id = str(item.get("id") or "")
                    if article is None and reason == "incomplete" and story_id.isdigit():
                        story = _get_json(
                            client,
                            config.STORY_URL.format(story_id=story_id),
                            None,
                            delay,
                            last_request,
                            counts,
                        )
                        last_request = time.monotonic()
                        if isinstance(story, dict):
                            article, reason = parse_article(story, allow_incomplete=True)
                    if article is None:
                        counts[reason] = counts.get(reason, 0) + 1
                        continue
                    if not robots.can_fetch(config.USER_AGENT, article["url"]):
                        counts["robots"] += 1
                        continue
                    if (
                        article["source_id"] in source_ids
                        or article["url"] in urls
                        or article["content_hash"] in hashes
                    ):
                        counts["duplicate"] += 1
                        continue
                    if db.insert_article(article):
                        source_ids.add(article["source_id"])
                        urls.add(article["url"])
                        hashes.add(article["content_hash"])
                        counts["added"] += 1
                        fresh += 1
                        progressed = True
                        if counts["added"] % 25 == 0:
                            print(f"  {counts['added']} articles", flush=True)
                stalls[section] = 0 if fresh else stalls[section] + 1
            if not progressed and all(stalls[section] >= 2 for section in config.SECTIONS):
                break

    elapsed = time.monotonic() - started
    print(
        f"Collected {counts['added']} articles in {elapsed:.0f}s "
        f"({counts['requests']} requests, delay {delay:.2f}s).",
        flush=True,
    )
    print(
        "Skipped "
        f"duplicate {counts['duplicate']}, premium {counts['premium']}, "
        f"sponsored {counts['sponsored']}, short {counts['short']}, "
        f"path {counts['path']}, robots {counts['robots']}, "
        f"incomplete {counts['incomplete']}.",
        flush=True,
    )
    if counts["added"] < target:
        print(
            f"Stopped at {counts['added']}. The sections did not yield {target} usable articles.",
            flush=True,
        )
    return counts["added"]


def parse_article(item: dict, allow_incomplete: bool = False) -> tuple[dict | None, str]:
    if not isinstance(item, dict):
        return None, "short"
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    if metadata.get("premiumStory") or metadata.get("premiumStoryWeb") or metadata.get("premiumStoryApp"):
        return None, "premium"
    if metadata.get("sponsored") or item.get("sponsored"):
        return None, "sponsored"
    kind = str(item.get("type") or "story").lower()
    if kind not in {"story", "article", "news"}:
        return None, "path"
    url = _clean_url(str(metadata.get("canonicalUrl") or metadata.get("url") or ""))
    if not url:
        return None, "path"
    parts = urlsplit(url)
    if parts.netloc != config.SOURCE_HOST or not path_allowed(parts.path):
        return None, "path"
    author = _authors(item, metadata)
    if any(marker in author.lower() for marker in SKIP_AUTHORS):
        return None, "sponsored"
    text = article_plain_text(item)
    char_count = metadata.get("charCount") or 0
    try:
        char_count = int(char_count)
    except (TypeError, ValueError):
        char_count = 0
    if len(text) < config.MIN_ARTICLE_CHARS:
        return None, "short"
    if (
        not allow_incomplete
        and char_count > 800
        and len(text) < int(char_count * 0.4)
    ):
        return None, "incomplete"
    title = html_to_text(str(item.get("headline") or item.get("title") or ""))
    title = re.sub(r"\s+", " ", title).strip()
    if len(title) < 8:
        return None, "short"
    published = _published(str(item.get("firstPublishedDate") or metadata.get("firstPublishedDate") or ""))
    if not published:
        return None, "short"
    extras = _extra_names(metadata)
    topics = topic_blob(find_topics(title, text, extras))
    digest = hashlib.sha256(re.sub(r"\s+", " ", text.lower()).encode()).hexdigest()
    path_parts = [part for part in parts.path.split("/") if part]
    if len(path_parts) >= 2 and not path_parts[1].endswith(".html"):
        section = "/".join(path_parts[:2])
    else:
        section = path_parts[0] if path_parts else ""
    return {
        "source_id": str(item.get("id") or digest[:16]),
        "url": url,
        "title": title,
        "author": author,
        "published_at": published,
        "section": section,
        "text": text,
        "topics": topics,
        "content_hash": digest,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, "ok"


def _extra_names(metadata: dict) -> list[str]:
    names: list[str] = []
    stocks = metadata.get("linkedStocks") or []
    if isinstance(stocks, list):
        for stock in stocks:
            if isinstance(stock, str):
                names.append(stock)
            elif isinstance(stock, dict):
                for key in ("name", "stockName", "companyName", "displayName", "title"):
                    value = stock.get(key)
                    if isinstance(value, str) and value.strip():
                        names.append(value.strip())
                        break
    keywords = metadata.get("keywords") or []
    if isinstance(keywords, list):
        for keyword in keywords:
            if isinstance(keyword, str) and 2 < len(keyword) <= 40:
                names.append(keyword.strip())
    return names


def _authors(item: dict, metadata: dict) -> str:
    authors = metadata.get("authors")
    if isinstance(authors, list):
        names = [author.strip() for author in authors if isinstance(author, str) and author.strip()]
        if names:
            return ", ".join(names)
    details = item.get("authorDetails") or metadata.get("authorsList") or []
    found: list[str] = []
    if isinstance(details, list):
        for detail in details:
            if isinstance(detail, str) and detail.strip():
                found.append(detail.strip())
            elif isinstance(detail, dict):
                name = detail.get("name") or detail.get("authorName")
                if isinstance(name, str) and name.strip():
                    found.append(name.strip())
    if found:
        return ", ".join(found)
    agency = metadata.get("agency")
    return agency.strip() if isinstance(agency, str) else ""


def _clean_url(url: str) -> str:
    url = url.strip()
    if url.startswith("/"):
        url = "https://www.livemint.com" + url
    if not url.startswith("http"):
        return ""
    parts = urlsplit(url)
    scheme = "https"
    path = parts.path or "/"
    return urlunsplit((scheme, parts.netloc.lower(), path, "", ""))


def _published(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    value = value.replace("Z", "+00:00")
    value = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_robots(client: httpx.Client, counts: dict) -> RobotFileParser:
    counts["requests"] += 1
    try:
        response = client.get(config.ROBOTS_URL, headers={"Accept": "text/plain, */*"})
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise SystemExit(f"Could not read robots.txt ({exc}). Stopping.") from exc
    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser


def _get_json(client, url, params, delay, last_request, counts) -> dict | None:
    _wait(delay, last_request)
    for attempt in range(3):
        counts["requests"] += 1
        try:
            response = client.get(url, params=params)
        except httpx.HTTPError as exc:
            print(f"  request failed ({exc}); retrying")
            time.sleep(delay * (attempt + 2))
            continue
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            retry_after = response.headers.get("Retry-After", "")
            try:
                pause = float(retry_after)
            except ValueError:
                pause = delay * (2 ** (attempt + 1))
            print(f"  HTTP {response.status_code}; sleeping {pause:.0f}s")
            time.sleep(pause)
            continue
        if response.status_code != 200:
            print(f"  HTTP {response.status_code} for {response.url}")
            return None
        try:
            payload = response.json()
        except ValueError:
            time.sleep(delay)
            continue
        return payload if isinstance(payload, dict) else None
    return None


def _wait(delay: float, last_request: float) -> None:
    if last_request <= 0:
        return
    remaining = delay - (time.monotonic() - last_request)
    if remaining > 0:
        time.sleep(remaining)


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect Livemint articles into the local archive.")
    parser.add_argument("--target", type=int, default=config.TARGET_ARTICLES)
    args = parser.parse_args()
    if args.target < 1 or args.target > 2000:
        raise SystemExit("--target must be between 1 and 2000")
    collect(args.target)


if __name__ == "__main__":
    main()

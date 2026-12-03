import pytest

from app import db
from app.scrape import parse_article
from app.text import chunk_text, html_to_text, is_boilerplate, path_allowed
from tests.corpus import seed_archive


@pytest.fixture()
def fresh_db():
    path = db.db_path()
    for suffix in ("", "-wal", "-shm"):
        candidate = path.parent / (path.name + suffix) if suffix else path
        if candidate.exists():
            candidate.unlink()
    db.init_db()
    yield


def test_boilerplate_and_html():
    assert is_boilerplate("Also read: markets rally after the decision")
    assert is_boilerplate("Catch all the Business News, Market News on Livemint.")
    assert not is_boilerplate("The repo rate decision is still with the committee this week.")
    assert "repo rate" in html_to_text("<p>The <strong>repo rate</strong> was discussed.</p><script>bad()</script>")


def test_paths():
    assert path_allowed("/economy/rbi-holds-rate-1.html")
    assert not path_allowed("/brand-stories/widget-1.html")
    assert not path_allowed("/videos/markets.html")
    assert not path_allowed("/hindi/economy/story.html")


def test_chunks_overlap_a_long_story():
    text = " ".join(f"Sentence number {i} discusses credit and liquidity in the banking system." for i in range(40))
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    assert chunks[0][-40:][:20] in chunks[1] or chunks[0][-80:] in text


def test_parse_skips_premium_ads_and_keeps_the_body():
    body = (
        "<p>The Reserve Bank of India kept the conversation on the repo rate going for another week, "
        "and bond traders marked their books while they waited for the formal statement from Mumbai.</p>"
    )
    item = {
        "id": 55,
        "type": "story",
        "headline": "RBI watches the <span>repo rate</span>",
        "firstPublishedDate": "2026-12-03T04:00:00+0000",
        "listElement": [
            {"type": "paragraph", "paragraph": {"body": body}},
            {"type": "paragraph", "paragraph": {"body": "<p>Also read: a different market story.</p>"}},
            {"type": "paragraph", "paragraph": {"body": "<p>Catch all the Business News on Livemint.</p>"}},
            {"type": "market", "paragraph": {"body": "<p>Widget quote that should not be stored.</p>"}},
        ],
        "metadata": {
            "canonicalUrl": "https://www.livemint.com/economy/rbi-watches-the-repo-rate-55.html",
            "authors": ["Meera Iyer"],
            "premiumStory": False,
            "sponsored": False,
            "charCount": 400,
            "keywords": ["RBI"],
        },
    }
    # Body is a bit short of the archive minimum, so pad via a second paragraph.
    item["listElement"].insert(
        1,
        {
            "type": "paragraph",
            "paragraph": {
                "body": "<p>" + ("Dealers said the curve stayed calm while the committee met. " * 8) + "</p>"
            },
        },
    )
    article, reason = parse_article(item)
    assert reason == "ok"
    assert article is not None
    assert article["title"] == "RBI watches the repo rate"
    assert article["url"].endswith("rbi-watches-the-repo-rate-55.html")
    assert "Also read" not in article["text"]
    assert "Catch all the Business News" not in article["text"]
    assert "Widget quote" not in article["text"]
    assert "repo rate" in article["text"]

    item["metadata"]["premiumStory"] = True
    assert parse_article(item)[1] == "premium"

    item["metadata"]["premiumStory"] = False
    item["metadata"]["canonicalUrl"] = "https://www.livemint.com/brand-stories/paid-55.html"
    assert parse_article(item)[1] == "path"


def test_seed_inserts(fresh_db):
    seed_archive()
    assert db.article_count() == 3

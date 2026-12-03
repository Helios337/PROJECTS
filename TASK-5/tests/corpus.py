"""Three stories, long enough to index, with almost no shared facts."""

from app import db

TAIL = (
    " Correspondents in Mumbai, Delhi, and Bengaluru compared notes before filing. "
    "The copy keeps the figures and the names as they appeared in the original dispatch. "
)


def story(core: str) -> str:
    text = core.strip()
    while len(text) < 480:
        text += TAIL
    return text


def seed_archive() -> None:
    db.init_db()
    rows = [
        dict(
            source_id="1001",
            url="https://www.livemint.com/economy/rbi-repo-rate-briefing-1001.html",
            title="RBI briefing weighs a repo rate move",
            author="Meera Iyer",
            published_at="2026-12-03T05:00:00Z",
            section="economy",
            topics="|rbi|",
            text=story(
                "The Reserve Bank of India told reporters that the monetary policy committee "
                "is weighing the repo rate. The committee discussed a move of 25 basis points "
                "in the repo rate, and several economists said the change was already priced "
                "in by the bond market. RBI officials declined to call the decision final."
            ),
        ),
        dict(
            source_id="1002",
            url="https://www.livemint.com/companies/news/adani-ports-cargo-1002.html",
            title="Adani Ports flags higher cargo volumes",
            author="Arun Desai",
            published_at="2026-11-20T05:00:00Z",
            section="companies/news",
            topics="|adani|adani ports|",
            text=story(
                "Adani Ports told the exchanges that cargo volumes at Mundra rose after a new "
                "berth opened. The company kept its full-year shipment target and said the "
                "Adani logistics arm would fund the berth from internal accruals."
            ),
        ),
        dict(
            source_id="1003",
            url="https://www.livemint.com/companies/company-results/infosys-revenue-1003.html",
            title="Infosys posts a steady quarter",
            author="Leela Krishnan",
            published_at="2026-10-01T05:00:00Z",
            section="companies/company-results",
            topics="|infosys|",
            text=story(
                "Infosys reported revenue that was broadly steady and kept its hiring plan "
                "unchanged. Management said large banking clients in Europe renewed work, "
                "while the margin band stayed where the board had set it in July."
            ),
        ),
    ]
    for row in rows:
        row["content_hash"] = row["source_id"]
        row["fetched_at"] = "2026-12-03T06:00:00Z"
        assert db.insert_article(row)

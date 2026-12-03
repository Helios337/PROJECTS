import re

import pytest

from app import db
from app.answer import expand_query, respond
from app.embed import HashEmbedder
from app.index import build_index
from app.retrieve import load_archive
from tests.corpus import seed_archive

WORD = re.compile(r"[a-z0-9]{4,}")


@pytest.fixture()
def archive():
    path = db.db_path()
    if path.exists():
        path.unlink()
    seed_archive()
    build_index(HashEmbedder())
    loaded = load_archive()
    assert loaded is not None and loaded.n > 0
    return loaded


def test_followups_expand_and_full_questions_do_not():
    previous = "What did the RBI say about the repo rate?"
    assert expand_query("How did services activity look this month?", previous, []) == (
        "How did services activity look this month?"
    )
    expanded = expand_query("how many basis points", previous, ["RBI briefing weighs a repo rate move"])
    assert "repo rate" in expanded
    assert "basis points" in expanded


def test_repo_rate_is_quoted_and_grounded(archive):
    result = respond(archive, "What did the RBI say about the repo rate?", use_model=False)
    assert result["abstained"] is False
    assert result["citations"][0]["url"].endswith("rbi-repo-rate-briefing-1001.html")
    assert "basis points" in result["answer"].lower()
    assert _grounded(result)


def test_unknown_question_is_refused(archive):
    result = respond(archive, "Who wrote the novel Middlemarch?", use_model=False)
    assert result["abstained"] is True
    assert result["answer"].startswith("I don't know")
    assert result["citations"] == []


def test_company_filter_stays_on_adani(archive):
    result = respond(
        archive,
        "What did the company say about cargo volumes?",
        company="Adani",
        use_model=False,
    )
    assert result["abstained"] is False
    assert all("adani-ports" in item["url"] for item in result["citations"])
    assert _grounded(result)


def test_date_filter_drops_the_december_story(archive):
    result = respond(
        archive,
        "What did the RBI say about the repo rate?",
        date_to="2026-10-15",
        use_model=False,
    )
    assert result["abstained"] is True
    assert result["answer"].startswith("I don't know")


def test_followup_remembers_the_rbi_story(archive):
    first = respond(archive, "What did the RBI say about the repo rate?", use_model=False)
    history = [
        {"role": "user", "content": "What did the RBI say about the repo rate?", "titles": []},
        {
            "role": "assistant",
            "content": first["answer"],
            "titles": [item["title"] for item in first["citations"]],
        },
    ]
    second = respond(archive, "how many basis points", history=history, use_model=False)
    assert second["abstained"] is False
    assert "25" in second["answer"]
    assert _grounded(second)


def _grounded(result: dict) -> bool:
    source = " ".join(item["excerpt"] for item in result["citations"]).lower()
    answer = re.sub(r"\[\d+\]", " ", result["answer"].lower())
    missing = [word for word in WORD.findall(answer) if word not in source]
    return not missing

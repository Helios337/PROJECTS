"""Answer from retrieved clips, or say I don't know."""

from __future__ import annotations

import re

import httpx

from . import config, db
from .retrieve import Archive, Hit, answerable, content_words, idf_coverage, tokenize

EMPTY = "I don't know. The archive has not been collected yet."
MISS = "I don't know. Nothing in this Livemint archive covers that."
FILTER_MISS = "I don't know. Nothing in this Livemint archive matches that company or date filter."
_FOLLOW = re.compile(
    r"^(and|also|what about|how about|why that|more on|more about)\b",
    re.I,
)
_RECENT = re.compile(r"\b(latest|last|today|recent|newest)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CITE = re.compile(r"\[(\d+)\]")


def expand_query(question: str, previous_question: str, previous_titles: list[str]) -> str:
    if not previous_question:
        return question
    words = question.split()
    pronoun = re.search(
        r"\b(it|they|them|their|he|she|his|her|its)\b",
        question,
        re.I,
    )
    if _FOLLOW.match(question) or len(words) <= 4 or (len(words) <= 6 and pronoun):
        extra = " ".join(title for title in previous_titles[:2] if title)
        return f"{previous_question.strip()[:300]} {question.strip()} {extra}".strip()
    return question


def respond(
    archive: Archive | None,
    question: str,
    *,
    history: list[dict] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    company: str | None = None,
    use_model: bool = True,
) -> dict:
    if archive is None or archive.n == 0:
        return _pack(EMPTY, True, "none", [])

    previous_question, previous_titles = _previous(history or [])
    expanded = expand_query(question, previous_question, previous_titles)
    search_query = f"{expanded} {company}".strip() if company else expanded
    article_ids = db.filtered_article_ids(date_from, date_to, company)
    if article_ids is not None and not article_ids:
        return _pack(FILTER_MISS, True, "none", [])

    hits = archive.search(
        search_query,
        article_ids=article_ids,
        limit=6,
        prefer_recent=_RECENT.search(question) is not None,
    )
    if not answerable(hits, question, archive):
        return _pack(MISS, True, "none", [])

    scoring_words = content_words(question)
    if company:
        scoring_words = content_words(f"{question} {company}")
    if not scoring_words and expanded != question:
        scoring_words = content_words(expanded)

    if use_model and config.openrouter_key():
        drafted = _model_answer(question, hits)
        checked = _accept_model(drafted, hits, archive) if drafted else None
        if checked == "abstain":
            return _pack(MISS, True, "model", [])
        if checked:
            text, used = checked
            return _pack(text, False, "model", _citations(used, text))

    text, used = _extractive(scoring_words, hits, archive)
    if not text or not used:
        return _pack(MISS, True, "extractive", [])
    return _pack(text, False, "extractive", _citations(used, text))


def _previous(history: list[dict]) -> tuple[str, list[str]]:
    question = ""
    titles: list[str] = []
    for item in history:
        if item.get("role") == "user":
            question = str(item.get("content") or "")
        elif item.get("role") == "assistant":
            titles = [str(title) for title in item.get("titles") or [] if title]
    return question, titles


def _extractive(words: list[str], hits: list[Hit], archive: Archive) -> tuple[str, list[Hit]]:
    scored: list[tuple[float, Hit, str]] = []
    for hit in hits[:5]:
        for sentence in _sentences(hit.text):
            coverage = idf_coverage(words, tokenize(sentence), archive.df, archive.n)
            if coverage <= 0:
                continue
            scored.append((coverage, hit, sentence))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] < 0.22:
        return "", []

    picked: list[tuple[Hit, str]] = []
    seen: set[str] = set()
    for _coverage, hit, sentence in scored:
        key = sentence[:90].lower()
        if key in seen:
            continue
        seen.add(key)
        picked.append((hit, sentence))
        if len(picked) == 3:
            break

    numbers: dict[str, int] = {}
    used: list[Hit] = []
    parts: list[str] = []
    for hit, sentence in picked:
        if hit.url not in numbers:
            numbers[hit.url] = len(numbers) + 1
            used.append(hit)
        parts.append(f"{sentence} [{numbers[hit.url]}]")
    return " ".join(parts), used


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    parts = [part.strip() for part in _SENTENCE.split(flat)]
    kept = [part for part in parts if len(part) >= 50]
    if kept:
        return kept
    if len(flat) >= 50:
        return [flat[:500]]
    return []


def _model_answer(question: str, hits: list[Hit]) -> str | None:
    excerpts = []
    for index, hit in enumerate(hits[:5], start=1):
        excerpts.append(
            f"[{index}] Title: {hit.title}\nDate: {hit.published_at}\n"
            f"Text: {hit.text[:1200]}"
        )
    payload = {
        "model": config.openrouter_model(),
        "temperature": 0,
        "max_tokens": 420,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You answer questions about Indian financial news using only the "
                    "numbered excerpts from a Livemint archive. Use only facts that "
                    "appear in the excerpts. End each factual sentence with the excerpt "
                    "number, like [1]. If the excerpts do not contain the answer, reply "
                    "with exactly: I don't know. Do not use outside knowledge. Do not "
                    "invent figures, dates, names, or causes. Write at most four sentences."
                ),
            },
            {
                "role": "user",
                "content": "Excerpts:\n\n" + "\n\n".join(excerpts) + f"\n\nQuestion: {question}",
            },
        ],
    }
    try:
        response = httpx.post(
            f"{config.openrouter_base()}/chat/completions",
            headers={
                "Authorization": f"Bearer {config.openrouter_key()}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30,
        )
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    try:
        body = response.json()
        return str(body["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _accept_model(text: str, hits: list[Hit], archive: Archive):
    cleaned = re.sub(r"https?://\S+", "", text).strip()
    cleaned = re.sub(r"\n+", " ", cleaned)
    if not cleaned:
        return None
    if re.match(r"i don't know\b", cleaned, re.I):
        return "abstain"
    markers = [int(number) for number in _CITE.findall(cleaned)]
    valid = [number for number in markers if 1 <= number <= len(hits[:5])]
    if not valid:
        return None
    pool = hits[:5]
    used = []
    seen = set()
    for number in valid:
        if number not in seen:
            seen.add(number)
            used.append(pool[number - 1])
    source = " ".join(hit.text for hit in used)
    bare = _CITE.sub("", cleaned)
    words = content_words(bare)
    if words:
        coverage = idf_coverage(words, tokenize(source), archive.df, archive.n)
        if coverage < 0.55:
            return None
    rewritten, ordered = _renumber(cleaned, pool)
    if not ordered:
        return None
    return rewritten, ordered


def _renumber(text: str, hits: list[Hit]) -> tuple[str, list[Hit]]:
    mapping: dict[int, int] = {}
    ordered: list[Hit] = []

    def replace(match: re.Match) -> str:
        number = int(match.group(1))
        if number < 1 or number > len(hits):
            return ""
        if number not in mapping:
            mapping[number] = len(mapping) + 1
            ordered.append(hits[number - 1])
        return f"[{mapping[number]}]"

    rewritten = re.sub(r"\s+", " ", _CITE.sub(replace, text)).strip()
    return rewritten, ordered


def _citations(hits: list[Hit], answer: str) -> list[dict]:
    quoted: dict[int, list[str]] = {index: [] for index in range(1, len(hits) + 1)}
    for match in re.finditer(r"([^[]+?)\[(\d+)\]", answer):
        number = int(match.group(2))
        bare = re.sub(r"\s+", " ", match.group(1)).strip()
        if bare and number in quoted:
            quoted[number].append(bare)
    citations = []
    for index, hit in enumerate(hits, start=1):
        excerpt = " ".join(quoted[index]).strip() or re.sub(r"\s+", " ", hit.text).strip()
        if len(excerpt) > 800:
            excerpt = excerpt[:800].rsplit(" ", 1)[0] + "…"
        citations.append(
            {
                "n": index,
                "title": hit.title,
                "url": hit.url,
                "author": hit.author,
                "published_at": hit.published_at,
                "section": hit.section,
                "excerpt": excerpt,
            }
        )
    return citations


def _pack(answer: str, abstained: bool, mode: str, citations: list[dict]) -> dict:
    if abstained:
        citations = []
    return {
        "answer": answer,
        "abstained": abstained,
        "mode": mode,
        "citations": citations,
    }

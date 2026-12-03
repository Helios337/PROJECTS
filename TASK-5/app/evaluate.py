"""Small accuracy check: refusal on misses, retrieval on rare terms, grounded wording."""

from __future__ import annotations

import json
import re

from .answer import _sentences, respond
from .config import ROOT
from .retrieve import load_archive

ABSTAIN_FILE = ROOT / "eval" / "abstain.json"
WORD = re.compile(r"[a-z0-9]{4,}")


def run() -> dict:
    archive = load_archive()
    if archive is None or archive.n == 0:
        raise SystemExit("Index is empty. Collect articles and run python -m app.index.")

    abstain_cases = json.loads(ABSTAIN_FILE.read_text())
    abstain_hits = 0
    abstain_rows = []
    for question in abstain_cases:
        result = respond(archive, question, use_model=False)
        ok = result["abstained"] and result["answer"].startswith("I don't know")
        abstain_hits += int(ok)
        abstain_rows.append({"question": question, "ok": ok, "answer": result["answer"]})

    retrieval_rows = []
    seen_articles = set()
    for index, record in enumerate(archive.records):
        if record["article_id"] in seen_articles:
            continue
        token = _rare_token(archive, index)
        if not token:
            continue
        seen_articles.add(record["article_id"])
        question = f"What has Livemint reported about {token}?"
        result = respond(archive, question, use_model=False)
        urls = [item["url"] for item in result["citations"]]
        ok = (not result["abstained"]) and record["url"] in urls and _grounded(result)
        retrieval_rows.append(
            {
                "question": question,
                "ok": ok,
                "expected": record["url"],
                "cited": urls,
                "abstained": result["abstained"],
            }
        )
        if len(retrieval_rows) >= 8:
            break

    realistic = _realistic(archive)
    report = {
        "abstain": {
            "passed": abstain_hits,
            "total": len(abstain_cases),
        },
        "retrieval": {
            "passed": sum(1 for row in retrieval_rows if row["ok"]),
            "total": len(retrieval_rows),
        },
        "realistic": realistic,
        "abstain_rows": abstain_rows,
        "retrieval_rows": retrieval_rows,
    }
    out = ROOT / "data" / "eval_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    _print(report)
    return report


def _rare_token(archive, index: int) -> str:
    record = archive.records[index]
    body = set(tokenize_words(record["text"]))
    long = set()
    for sentence in _sentences(record["text"]):
        long.update(tokenize_words(sentence))
    for token in sorted(body, key=lambda word: (archive.df[word], word)):
        if token in long and archive.df[token] <= 2 and len(token) >= 6 and token.isalpha():
            return token
    return ""


def tokenize_words(text: str) -> list[str]:
    from .retrieve import tokenize

    return tokenize(text)


def _realistic(archive) -> list[dict]:
    blob_by_url = {}
    for record in archive.records:
        blob_by_url.setdefault(record["url"], "")
        blob_by_url[record["url"]] += " " + record["text"].lower() + " " + record["title"].lower()
    checks = []
    if any("rbi" in blob and "repo" in blob for blob in blob_by_url.values()):
        result = respond(archive, "What did the RBI say about the repo rate?", use_model=False)
        cited = " ".join(item["excerpt"].lower() + " " + item["title"].lower() for item in result["citations"])
        checks.append(
            {
                "question": "What did the RBI say about the repo rate?",
                "ok": (not result["abstained"]) and "rbi" in cited and "repo" in cited and _grounded(result),
            }
        )
    if any("adani" in blob for blob in blob_by_url.values()):
        result = respond(archive, "What's the latest on Adani Group?", use_model=False)
        cited = " ".join(item["excerpt"].lower() + " " + item["title"].lower() for item in result["citations"])
        checks.append(
            {
                "question": "What's the latest on Adani Group?",
                "ok": (not result["abstained"]) and "adani" in cited and _grounded(result),
            }
        )
    return checks


def _grounded(result: dict) -> bool:
    if result["abstained"]:
        return False
    source = " ".join(item["excerpt"] for item in result["citations"]).lower()
    answer = re.sub(r"\[\d+\]", " ", result["answer"].lower())
    missing = [word for word in WORD.findall(answer) if word not in source]
    return not missing


def _print(report: dict) -> None:
    abstain = report["abstain"]
    retrieval = report["retrieval"]
    print(f"Abstain {abstain['passed']}/{abstain['total']}")
    print(f"Retrieval hit {retrieval['passed']}/{retrieval['total']}")
    for row in report["realistic"]:
        print(f"Realistic {'ok' if row['ok'] else 'miss'}: {row['question']}")
    for row in report["retrieval_rows"]:
        if not row["ok"]:
            print(f"  miss: {row['question']}")


def main() -> None:
    report = run()
    abstain_ok = report["abstain"]["passed"] == report["abstain"]["total"] and report["abstain"]["total"] > 0
    retrieval_ok = report["retrieval"]["total"] > 0 and (
        report["retrieval"]["passed"] / report["retrieval"]["total"] >= 0.75
    )
    realistic_ok = all(row["ok"] for row in report["realistic"])
    if not (abstain_ok and retrieval_ok and realistic_ok):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

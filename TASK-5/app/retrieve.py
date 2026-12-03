"""Hybrid retrieval: BM25 plus cosine, fused with reciprocal rank."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from . import db
from .embed import l2norm, make_embedder

STOP = {
    "a", "an", "the", "and", "or", "of", "on", "in", "to", "for", "from", "by",
    "with", "at", "as", "is", "are", "was", "were", "be", "been", "being",
    "it", "its", "this", "that", "those", "these", "they", "them", "their",
    "he", "she", "his", "her", "we", "you", "your", "i", "me", "my",
    "what", "whats", "when", "where", "who", "why", "how", "did", "does", "do",
    "about", "latest", "last", "recent", "news", "update", "updates", "tell",
    "please", "archive", "livemint", "reported", "report", "say", "said",
    "has", "have", "had", "will", "would", "can", "could", "should", "may",
    "into", "over", "after", "before", "than", "then", "also", "just", "more",
    "most", "some", "any", "not", "no", "yes", "if", "but", "so", "such",
}

_TOKEN = re.compile(r"[a-z0-9]+")
RRF_K = 60


@dataclass
class Hit:
    chunk_id: int
    article_id: int
    title: str
    url: str
    author: str
    published_at: str
    section: str
    text: str
    cosine: float
    lexical: float


class Archive:
    def __init__(self, records: list[dict], matrix: np.ndarray, embedder) -> None:
        self.records = records
        self.matrix = matrix
        self.embedder = embedder
        self.tokens = [tokenize(f"{row['title']} {row['text']}") or ["empty"] for row in records]
        self.df: Counter[str] = Counter()
        for tokens in self.tokens:
            self.df.update(set(tokens))
        self.n = len(records)
        self._bm25 = BM25Okapi(self.tokens) if records else None

    def search(
        self,
        query: str,
        *,
        article_ids: set[int] | None = None,
        limit: int = 6,
        prefer_recent: bool = False,
    ) -> list[Hit]:
        if not self.records:
            return []
        allowed = [
            index
            for index, row in enumerate(self.records)
            if article_ids is None or row["article_id"] in article_ids
        ]
        if not allowed:
            return []
        query_tokens = tokenize(query)
        content = content_words(query)
        qvec = np.asarray(l2norm(self.embedder.embed_query(query)), dtype=np.float32).reshape(-1)
        sims = self.matrix[allowed] @ qvec
        semantic_order = [allowed[i] for i in np.argsort(-sims)[:40]]

        if self._bm25 is None or not query_tokens:
            lexical_order = semantic_order
        else:
            raw = self._bm25.get_scores(query_tokens)
            allowed_set = set(allowed)
            lexical_order = [index for index in np.argsort(-raw) if int(index) in allowed_set][:40]

        fused = _rrf([semantic_order, lexical_order])
        if prefer_recent:
            fused = _with_recency(fused, self.records)
        ranked = sorted(fused, key=fused.get, reverse=True)
        hits: list[Hit] = []
        sim_by_index = {allowed[i]: float(sims[i]) for i in range(len(allowed))}
        for index in ranked:
            row = self.records[index]
            lexical = idf_coverage(content, self.tokens[index], self.df, self.n)
            hits.append(
                Hit(
                    chunk_id=row["chunk_id"],
                    article_id=row["article_id"],
                    title=row["title"],
                    url=row["url"],
                    author=row["author"],
                    published_at=row["published_at"],
                    section=row["section"],
                    text=row["text"],
                    cosine=sim_by_index.get(index, 0.0),
                    lexical=lexical,
                )
            )
            if len(hits) >= 30:
                break
        return _diversify(hits, limit)


def load_archive() -> Archive | None:
    db.init_db()
    expected = db.meta_value("embedder")
    rows = db.load_chunk_rows()
    if not rows or not expected:
        return None
    embedder = make_embedder()
    if embedder.name != expected:
        print(
            f"Index was built with {expected}, but this process uses {embedder.name}. "
            "Run python -m app.index again."
        )
        return None
    dim = int(db.meta_value("dim") or "0")
    matrix = np.vstack(
        [np.frombuffer(row["embedding"], dtype=np.float32).copy() for row in rows]
    )
    if matrix.shape[1] != dim:
        return None
    records = [
        {
            "chunk_id": int(row["chunk_id"]),
            "article_id": int(row["article_id"]),
            "title": row["title"],
            "url": row["url"],
            "author": row["author"] or "",
            "published_at": row["published_at"],
            "section": row["section"] or "",
            "text": row["text"],
        }
        for row in rows
    ]
    return Archive(records, l2norm(matrix), embedder)


def tokenize(text: str) -> list[str]:
    return [
        token
        for token in _TOKEN.findall(text.lower())
        if token not in STOP and (len(token) > 1 or token.isdigit())
    ]


def content_words(text: str) -> list[str]:
    return tokenize(text)


def idf_coverage(words: list[str], doc_tokens: list[str], df: Counter, n_docs: int) -> float:
    if not words or n_docs <= 0:
        return 0.0
    present = set(doc_tokens)
    unique = list(dict.fromkeys(words))
    weights = []
    hit = 0.0
    for word in unique:
        weight = math.log((n_docs + 1) / (df.get(word, 0) + 1)) + 1.0
        weights.append(weight)
        if word in present:
            hit += weight
    total = sum(weights)
    return hit / total if total else 0.0


def rare_terms_satisfied(question: str, hits: list[Hit], archive: Archive) -> bool:
    """Rare or specific query terms must appear in the retrieved clips, not just stopwords."""
    source: set[str] = set()
    for hit in hits[:4]:
        source.update(tokenize(f"{hit.title} {hit.text}"))
    for word in content_words(question):
        if len(word) < 6:
            continue
        rare = archive.df.get(word, 0) <= 2
        specific = len(word) >= 9
        if (rare or specific) and word not in source:
            return False
    return True


def answerable(hits: list[Hit], question: str, archive: Archive) -> bool:
    if not hits:
        return False
    if not rare_terms_satisfied(question, hits, archive):
        return False
    best_lexical = max(hit.lexical for hit in hits[:4])
    best_cosine = max(hit.cosine for hit in hits[:4])
    if best_lexical >= 0.42:
        return True
    if best_lexical >= 0.28 and best_cosine >= 0.38:
        return True
    if best_lexical < 0.18:
        return False
    return best_cosine >= 0.55 and best_lexical >= 0.22


def _rrf(rankings: list[list[int]]) -> dict[int, float]:
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, index in enumerate(ranking):
            scores[index] = scores.get(index, 0.0) + 1.0 / (RRF_K + rank + 1)
    return scores


def _with_recency(scores: dict[int, float], records: list[dict]) -> dict[int, float]:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    adjusted = {}
    for index, score in scores.items():
        raw = records[index]["published_at"]
        try:
            published = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            age_days = max(0.0, (now - published).total_seconds() / 86400)
        except ValueError:
            age_days = 30
        bonus = 0.012 * math.exp(-age_days / 21)
        adjusted[index] = score + bonus
    return adjusted


def _diversify(hits: list[Hit], limit: int) -> list[Hit]:
    primary: list[Hit] = []
    rest: list[Hit] = []
    seen: set[int] = set()
    for hit in hits:
        if hit.article_id in seen:
            rest.append(hit)
        else:
            seen.add(hit.article_id)
            primary.append(hit)
    chosen = primary[:limit]
    for hit in rest:
        if len(chosen) >= limit:
            break
        chosen.append(hit)
    return chosen

"""Chunk the archive and store a normalized vector next to each chunk."""

from __future__ import annotations

import argparse

import numpy as np

from . import db
from .embed import make_embedder
from .text import chunk_text


def build_index(embedder=None) -> int:
    db.init_db()
    embedder = embedder or make_embedder()
    articles = db.list_articles()
    records: list[dict] = []
    payloads: list[str] = []
    for article in articles:
        pieces = chunk_text(article["text"])
        for index, piece in enumerate(pieces):
            records.append(
                {
                    "article_id": int(article["id"]),
                    "idx": index,
                    "text": piece,
                }
            )
            payloads.append(f"{article['title']}\n{piece}")
    if not records:
        db.replace_chunks([], embedder.name, getattr(embedder, "dim", 0))
        print("No articles to index.")
        return 0

    batches = []
    step = 32
    for start in range(0, len(payloads), step):
        batches.append(embedder.embed_passages(payloads[start : start + step]))
        done = min(start + step, len(payloads))
        if done % 256 == 0 or done == len(payloads):
            print(f"  embedded {done}/{len(payloads)}")
    matrix = np.vstack(batches).astype(np.float32)
    rows = [
        (record["article_id"], record["idx"], record["text"], matrix[i].tobytes())
        for i, record in enumerate(records)
    ]
    db.replace_chunks(rows, embedder.name, int(matrix.shape[1]))
    print(f"Indexed {len(rows)} chunks from {len(articles)} articles with {embedder.name}.")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed archive chunks into SQLite.")
    parser.parse_args()
    build_index()


if __name__ == "__main__":
    main()

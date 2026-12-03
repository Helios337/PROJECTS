"""SQLite archive: articles, chunk vectors, and the conversation log."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from .config import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    section TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    topics TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL,
    UNIQUE(article_id, idx)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_chunks_article ON chunks(article_id);
CREATE INDEX IF NOT EXISTS idx_messages_convo ON messages(conversation_id, id);
"""


def init_db() -> None:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def article_count() -> int:
    with connect() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])


def known_keys() -> tuple[set[str], set[str], set[str]]:
    with connect() as conn:
        rows = conn.execute("SELECT source_id, url, content_hash FROM articles").fetchall()
    return (
        {row["source_id"] for row in rows},
        {row["url"] for row in rows},
        {row["content_hash"] for row in rows},
    )


def insert_article(article: dict) -> bool:
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO articles
                (source_id, url, title, author, published_at, section, text,
                 topics, content_hash, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                article["source_id"],
                article["url"],
                article["title"],
                article["author"],
                article["published_at"],
                article["section"],
                article["text"],
                article["topics"],
                article["content_hash"],
                article["fetched_at"],
            ),
        )
        return cur.rowcount == 1


def list_articles() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM articles ORDER BY published_at DESC, id"
        ).fetchall()


def filtered_article_ids(date_from: str | None, date_to: str | None, company: str | None) -> set[int] | None:
    """None means no filter. An empty set means the filter matched nothing."""
    if not date_from and not date_to and not company:
        return None
    sql = "SELECT id FROM articles WHERE 1 = 1"
    params: list[str] = []
    if date_from:
        sql += " AND substr(published_at, 1, 10) >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND substr(published_at, 1, 10) <= ?"
        params.append(date_to)
    if company:
        escaped = (
            company.lower()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        like = f"%{escaped}%"
        sql += (
            " AND (lower(topics) LIKE ? ESCAPE '\\'"
            " OR lower(title) LIKE ? ESCAPE '\\'"
            " OR lower(text) LIKE ? ESCAPE '\\')"
        )
        params.extend([like, like, like])
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {int(row["id"]) for row in rows}


def replace_chunks(rows: list[tuple], embedder_name: str, dim: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM chunks")
        conn.executemany(
            """
            INSERT INTO chunks (article_id, idx, text, embedding)
            VALUES (?, ?, ?, ?)
            """,
            rows,
        )
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('embedder', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (embedder_name,),
        )
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('dim', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(dim),),
        )


def meta_value(key: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return None if row is None else str(row["value"])


def load_chunk_rows() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            """
            SELECT c.id AS chunk_id, c.article_id, c.idx, c.text, c.embedding,
                   a.title, a.url, a.author, a.published_at, a.section
            FROM chunks c
            JOIN articles a ON a.id = c.article_id
            ORDER BY c.id
            """
        ).fetchall()


def stats() -> dict:
    with connect() as conn:
        articles = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
        span = conn.execute(
            "SELECT MIN(published_at), MAX(published_at) FROM articles"
        ).fetchone()
    return {
        "articles": articles,
        "chunks": chunks,
        "oldest": span[0],
        "newest": span[1],
        "source": "Livemint",
    }


def ensure_conversation(conversation_id: str, created_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO conversations (id, created_at) VALUES (?, ?)",
            (conversation_id, created_at),
        )


def recent_messages(conversation_id: str, limit: int = 8) -> list[sqlite3.Row]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT role, content, citations FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()
    return list(reversed(rows))


def save_message(
    conversation_id: str,
    role: str,
    content: str,
    citations_json: str,
    created_at: str,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO messages (conversation_id, role, content, citations, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conversation_id, role, content, citations_json, created_at),
        )

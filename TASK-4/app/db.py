import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

STATUSES = ["new", "shortlisted", "interview", "passed"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    email_norm TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    link TEXT NOT NULL,
    current_role TEXT NOT NULL,
    why_fit TEXT NOT NULL,
    resume_path TEXT,
    resume_name TEXT,
    resume_size INTEGER,
    ip_hash TEXT,
    user_agent TEXT,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS idx_applications_created ON applications(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status, created_at DESC);

CREATE TABLE IF NOT EXISTS form_tokens (
    token TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ip_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_ip ON attempts(ip_hash, created_at DESC);

CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id),
    kind TEXT NOT NULL,
    to_addr TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_outbox_status ON outbox(status, id);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    ip_hash TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind, created_at DESC);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)


def create_form_token(token: str) -> None:
    with db() as conn:
        conn.execute(
            "DELETE FROM form_tokens WHERE created_at < datetime('now', '-3 days')"
        )
        conn.execute(
            "INSERT INTO form_tokens (token, created_at) VALUES (?, ?)",
            (token, now()),
        )


def get_form_token(token: str) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM form_tokens WHERE token = ?", (token,)
        ).fetchone()


def use_form_token(token: str) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE form_tokens SET used_at = ? WHERE token = ? AND used_at IS NULL",
            (now(), token),
        )


def count_attempts(ip_hash: str, since: str) -> int:
    with db() as conn:
        return conn.execute(
            "SELECT count(*) FROM attempts WHERE ip_hash = ? AND created_at >= ?",
            (ip_hash, since),
        ).fetchone()[0]


def record_attempt(ip_hash: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO attempts (ip_hash, created_at) VALUES (?, ?)",
            (ip_hash, now()),
        )


def find_by_email(email_norm: str) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute(
            "SELECT ref, created_at FROM applications WHERE email_norm = ?",
            (email_norm,),
        ).fetchone()


def new_ref(conn: sqlite3.Connection) -> str:
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    for _ in range(20):
        ref = "APP-" + "".join(secrets.choice(alphabet) for _ in range(6))
        if not conn.execute("SELECT 1 FROM applications WHERE ref = ?", (ref,)).fetchone():
            return ref
    raise RuntimeError("Could not generate a unique application reference")


def insert_application(conn: sqlite3.Connection, ref: str, fields: dict) -> int:
    cursor = conn.execute(
        """
        INSERT INTO applications (
            ref, created_at, name, email, email_norm, phone, link,
            current_role, why_fit, resume_path, resume_name, resume_size,
            ip_hash, user_agent
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ref,
            now(),
            fields["name"],
            fields["email"],
            fields["email_norm"],
            fields["phone"],
            fields["link"],
            fields["current_role"],
            fields["why_fit"],
            fields.get("resume_path"),
            fields.get("resume_name"),
            fields.get("resume_size"),
            fields.get("ip_hash"),
            fields.get("user_agent"),
        ),
    )
    return cursor.lastrowid


def get_application(ref: str) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM applications WHERE ref = ?", (ref,)
        ).fetchone()


def notifications_for(application_id: int) -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM outbox WHERE application_id = ? ORDER BY id",
            (application_id,),
        ).fetchall()


def record_event(kind: str, ip_hash: str | None = None) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO events (kind, ip_hash, created_at) VALUES (?, ?, ?)",
            (kind, ip_hash, now()),
        )


def list_applications(
    query: str | None, status: str | None, limit: int | None = 300
) -> list[sqlite3.Row]:
    sql = "SELECT * FROM applications WHERE 1 = 1"
    params: list[str] = []
    if status and status in STATUSES:
        sql += " AND status = ?"
        params.append(status)
    if query:
        like = f"%{query.strip()}%"
        sql += (
            " AND (name LIKE ? OR email LIKE ? OR current_role LIKE ?"
            " OR ref LIKE ? OR why_fit LIKE ?)"
        )
        params.extend([like] * 5)
    sql += " ORDER BY created_at DESC, id DESC"
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    with db() as conn:
        return conn.execute(sql, params).fetchall()


def admin_stats() -> dict:
    week_ago = "datetime('now', '-7 days')"
    month_ago = "datetime('now', '-30 days')"
    with db() as conn:
        by_status = {
            row["status"]: row["count"]
            for row in conn.execute(
                "SELECT status, count(*) AS count FROM applications GROUP BY status"
            )
        }
        total = sum(by_status.values())
        this_week = conn.execute(
            f"SELECT count(*) FROM applications WHERE created_at >= {week_ago}"
        ).fetchone()[0]
        with_resume = conn.execute(
            "SELECT count(*) FROM applications WHERE resume_path IS NOT NULL"
        ).fetchone()[0]
        views = conn.execute(
            f"SELECT count(*) FROM events WHERE kind = 'view' AND created_at >= {month_ago}"
        ).fetchone()[0]
        visitors = conn.execute(
            f"SELECT count(DISTINCT ip_hash) FROM events WHERE kind = 'view'"
            f" AND ip_hash IS NOT NULL AND created_at >= {month_ago}"
        ).fetchone()[0]
        starts = conn.execute(
            f"SELECT count(*) FROM events WHERE kind = 'start' AND created_at >= {month_ago}"
        ).fetchone()[0]
        recent = conn.execute(
            f"SELECT count(*) FROM applications WHERE created_at >= {month_ago}"
        ).fetchone()[0]
    conversion = round((recent / visitors) * 100, 1) if visitors else 0.0
    return {
        "total": total,
        "by_status": by_status,
        "new": by_status.get("new", 0),
        "shortlisted": by_status.get("shortlisted", 0),
        "interview": by_status.get("interview", 0),
        "passed": by_status.get("passed", 0),
        "this_week": this_week,
        "with_resume": with_resume,
        "views": views,
        "visitors": visitors,
        "starts": starts,
        "recent": recent,
        "conversion": conversion,
    }


def set_status(ref: str, status: str) -> bool:
    if status not in STATUSES:
        return False
    with db() as conn:
        cursor = conn.execute(
            "UPDATE applications SET status = ? WHERE ref = ?", (status, ref)
        )
        return cursor.rowcount > 0


def pending_notifications(limit: int = 25) -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM outbox WHERE status = 'pending' AND attempts < 5"
            " ORDER BY id LIMIT ?",
            (limit,),
        ).fetchall()


def mark_sent(notification_id: int) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE outbox SET status = 'sent', sent_at = ?, error = NULL,"
            " attempts = attempts + 1 WHERE id = ?",
            (now(), notification_id),
        )


def mark_failed(notification_id: int, error: str, final: bool) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE outbox SET status = ?, error = ?, attempts = attempts + 1 WHERE id = ?",
            ("failed" if final else "pending", error[:400], notification_id),
        )


def reset_failed_notifications(application_id: int) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE outbox SET status = 'pending', attempts = 0, error = NULL"
            " WHERE application_id = ? AND status = 'failed'",
            (application_id,),
        )

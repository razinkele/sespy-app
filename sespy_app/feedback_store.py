"""SQLite feedback store — pure data layer (no Shiny). Ported from the BowTie app."""
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# Where the store lives (razinkele/SESPy#36). The home is the app directory,
# one level above this package: <app>/logs/feedback.db, outside the sespy_app/
# that a deploy swaps out. On the server the deploy copies sespy_app/ straight
# into the app dir (MosaicSES symlinks it; resolve() follows the link), so
# <app> is the Shiny Server app dir. The deploy moves the store there only once
# the code running on the server carries the marker line below, so the default
# is chosen on EVERY call: a process that imported this module before the move
# follows the store on its next call. Until <app>/logs/feedback.db exists (and
# always in a dev checkout, where <repo>/logs/feedback.db does not), the legacy
# package path is used. deploy/deploy.sh greps for the marker; keep it exactly.
# feedback-store-home: app-dir
_APP_DB = Path(__file__).resolve().parent.parent / "logs" / "feedback.db"
# Legacy home: sespy_app/logs/feedback.db (package-internal; gitignored).
_DEFAULT_DB = Path(__file__).resolve().parent / "logs" / "feedback.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    category TEXT,
    message TEXT,
    rating INTEGER,
    status TEXT NOT NULL DEFAULT 'open',
    resolved_at TEXT,
    resolved_note TEXT,
    commit_sha TEXT
)
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db_path(db_path=None) -> Path:
    """Resolution precedence: explicit arg > SESPY_FEEDBACK_DB env > default.
    The default is re-chosen per call: <app>/logs/feedback.db if that file
    exists, else the legacy sespy_app/logs/feedback.db."""
    if db_path is not None:
        return Path(db_path)
    env = os.environ.get("SESPY_FEEDBACK_DB")
    if env:
        return Path(env)
    return _APP_DB if _APP_DB.is_file() else _DEFAULT_DB


def db_path(db=None) -> Path:
    """Public wrapper — stable API for callers."""
    return _db_path(db)


def _connect(db_path=None) -> sqlite3.Connection:
    """Short-lived connection; ensures the dir + schema (idempotent). WAL + 5s
    timeout so concurrent Shiny sessions don't surface 'database is locked'."""
    path = _db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_SCHEMA)
    return conn


def add(message, rating, category, *, db_path=None) -> int:
    try:
        with closing(_connect(db_path)) as conn, conn:
            cur = conn.execute(
                "INSERT INTO feedback (created_at, category, message, rating, status) "
                "VALUES (?, ?, ?, ?, 'open')",
                (_now_iso(), category, message, rating),
            )
            row_id = int(cur.lastrowid)
            logger.info("feedback_store.add status=ok id=%d category=%s rating=%s", row_id, category, rating)
            return row_id
    except Exception as e:
        logger.error("feedback_store.add status=error reason=%s", type(e).__name__)
        raise


def list_entries(status=None, limit=500, *, db_path=None) -> list[dict]:
    with closing(_connect(db_path)) as conn:
        if status is None:
            rows = conn.execute(
                "SELECT * FROM feedback ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM feedback WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        return [dict(r) for r in rows]


def get(entry_id, *, db_path=None) -> dict | None:
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT * FROM feedback WHERE id = ?", (entry_id,)
        ).fetchone()
        return dict(row) if row else None

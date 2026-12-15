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


def _open_app_db() -> sqlite3.Connection | None:
    """Open <app>/logs/feedback.db read-write WITHOUT creating it (or its dir).
    The app never creates the app-dir store: only the deploy puts it there.
    If a deploy moved it between the is_file() check and this open (a
    rollback hands it back to the package), creating it here would leave a
    stray store that every worker then prefers. None only if the store is
    gone; if it is still there but cannot be opened (permissions, I/O), the
    error propagates, so feedback is never diverted into the legacy path
    while the live store exists. The connection setup (WAL, schema) counts as
    part of the open: a move right after connect() can fail it too."""
    try:
        conn = sqlite3.connect(f"{_APP_DB.as_uri()}?mode=rw", uri=True, timeout=5.0)
    except sqlite3.OperationalError:
        if _APP_DB.exists():
            raise
        return None
    try:
        _setup(conn)
    except sqlite3.OperationalError:
        conn.close()
        if _APP_DB.exists():
            raise
        return None
    return conn


def _setup(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_SCHEMA)


def _connect(db_path=None) -> sqlite3.Connection:
    """Short-lived connection; ensures the dir + schema (idempotent). WAL + 5s
    timeout so concurrent Shiny sessions don't surface 'database is locked'.
    An explicit or SESPY_FEEDBACK_DB path is created if missing; the app-dir
    default is only ever opened (re-resolved once, then the legacy path)."""
    path = _db_path(db_path)
    conn = None
    explicit = db_path is not None or bool(os.environ.get("SESPY_FEEDBACK_DB"))
    if not explicit:
        for _ in range(2):
            if path != _APP_DB:
                break
            conn = _open_app_db()
            if conn is not None:
                break
            path = _db_path()   # the store moved: re-resolve
        if conn is None and path == _APP_DB:
            path = _DEFAULT_DB
    if conn is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=5.0)
        _setup(conn)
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

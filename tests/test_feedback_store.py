import importlib.util
import shutil
import sqlite3
from pathlib import Path

import pytest

from sespy_app import feedback_store


def test_add_and_get(tmp_path):
    db = tmp_path / "fb.db"
    fid = feedback_store.add("It froze on export", 2, "bug", db_path=db)
    assert isinstance(fid, int) and fid >= 1
    row = feedback_store.get(fid, db_path=db)
    assert row["message"] == "It froze on export"
    assert row["rating"] == 2
    assert row["category"] == "bug"
    assert row["status"] == "open"
    assert row["created_at"]  # ISO timestamp present


def test_list_entries_newest_first(tmp_path):
    db = tmp_path / "fb.db"
    feedback_store.add("first", 3, "general", db_path=db)
    feedback_store.add("second", 5, "suggestion", db_path=db)
    rows = feedback_store.list_entries(db_path=db)
    assert [r["message"] for r in rows] == ["second", "first"]


def test_db_path_honors_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SESPY_FEEDBACK_DB", str(tmp_path / "envfb.db"))
    assert feedback_store.db_path() == tmp_path / "envfb.db"


def test_connect_creates_missing_dir(tmp_path):
    nested = tmp_path / "logs" / "feedback.db"   # parent does not exist yet
    fid = feedback_store.add("x", 1, "bug", db_path=nested)
    assert nested.exists() and fid >= 1


# --- store home (razinkele/SESPy#36) -----------------------------------------
# Each test loads a COPY of the module from <tmp>/<app>/sespy_app/, so the
# home is derived from __file__ exactly as on the server, never from this repo.
_SRC = Path(feedback_store.__file__)


def _load_copy(app_dir: Path, name: str):
    dst = app_dir / "sespy_app" / "feedback_store.py"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_SRC, dst)
    spec = importlib.util.spec_from_file_location(name, dst)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_marker_line_present():
    # deploy/deploy.sh greps for this exact line to tell whether the installed
    # code follows a store at <app>/logs.
    lines = _SRC.read_text(encoding="utf-8").splitlines()
    assert "# feedback-store-home: app-dir" in lines


def test_default_switches_to_app_dir_per_call(tmp_path, monkeypatch):
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_switch")
    legacy = app / "sespy_app" / "logs" / "feedback.db"
    home = app / "logs" / "feedback.db"
    # before the move: the legacy package path, and it is not created at <app>
    assert fs.db_path() == legacy
    fs.add("before move", 3, "general")
    assert legacy.is_file() and not home.exists()
    # the deploy moves the whole logs/ dir; the SAME imported module follows it
    home.parent.parent.mkdir(parents=True, exist_ok=True)
    (app / "sespy_app" / "logs").rename(app / "logs")
    assert fs.db_path() == home
    fs.add("after move", 4, "general")
    assert [r["message"] for r in fs.list_entries()] == ["after move", "before move"]
    assert not legacy.exists(), "no store recreated at the old path"


def test_fresh_app_store_wins_over_legacy(tmp_path, monkeypatch):
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_fresh")
    fs.add("legacy row", 1, "bug")
    home = app / "logs" / "feedback.db"
    fs.add("app row", 2, "bug", db_path=home)   # <app>/logs/feedback.db appears
    assert fs.db_path() == home
    assert [r["message"] for r in fs.list_entries()] == ["app row"]


def test_env_beats_app_dir_store(tmp_path, monkeypatch):
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_env")
    fs.add("x", 1, "bug", db_path=app / "logs" / "feedback.db")
    monkeypatch.setenv("SESPY_FEEDBACK_DB", str(tmp_path / "env.db"))
    assert fs.db_path() == tmp_path / "env.db"
    assert fs.db_path(tmp_path / "arg.db") == tmp_path / "arg.db"


def test_dev_checkout_keeps_package_path(tmp_path, monkeypatch):
    """A dev checkout has no <repo>/logs/feedback.db: nothing changes, and an
    empty <repo>/logs/ dir (no feedback.db) does not count as the store."""
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    repo = tmp_path / "repo"
    fs = _load_copy(repo, "fs_dev")
    want = repo / "sespy_app" / "logs" / "feedback.db"
    assert fs.db_path() == want
    (repo / "logs").mkdir()
    assert fs.db_path() == want
    fs.add("dev", 5, "general")
    assert want.is_file() and not (repo / "logs" / "feedback.db").exists()


def test_app_dir_store_moved_before_open_is_never_recreated(tmp_path, monkeypatch):
    """A rollback moves <app>/logs into the package between is_file() and the
    open: the app must not recreate <app>/logs (a stray every worker would
    then prefer); the row lands in the moved store at the legacy path."""
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_race")
    home = app / "logs" / "feedback.db"
    fs.add("before", 3, "general", db_path=home)
    real_connect = fs.sqlite3.connect
    moved = []

    def racing_connect(target, *a, **kw):
        if not moved and kw.get("uri"):
            (app / "logs").rename(app / "sespy_app" / "logs")   # the deploy's mv -T
            moved.append(True)
        return real_connect(target, *a, **kw)

    monkeypatch.setattr(fs.sqlite3, "connect", racing_connect)
    assert fs.db_path() == home        # resolved to the app dir ...
    fs.add("during move", 4, "general")  # ... which vanishes before the open
    assert moved
    assert not (app / "logs").exists(), "the app recreated <app>/logs"
    legacy = app / "sespy_app" / "logs" / "feedback.db"
    assert [r["message"] for r in fs.list_entries()] == ["during move", "before"]
    assert fs.db_path() == legacy


def test_app_dir_default_is_never_created(tmp_path, monkeypatch):
    """Even when resolution keeps pointing at the app dir (the file vanishes
    on every open), the app falls back to the legacy store and never creates
    <app>/logs. Explicit and env paths are still created when missing."""
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_nocreate")
    monkeypatch.setattr(fs, "_db_path", lambda db_path=None: fs._APP_DB)
    fs.add("x", 1, "bug")
    assert not (app / "logs").exists()
    assert (app / "sespy_app" / "logs" / "feedback.db").is_file()


def test_env_path_still_created(tmp_path, monkeypatch):
    env_db = tmp_path / "envdir" / "fb.db"
    monkeypatch.setenv("SESPY_FEEDBACK_DB", str(env_db))
    feedback_store.add("y", 1, "bug")
    assert env_db.is_file()


def test_unopenable_app_store_raises_instead_of_diverting(tmp_path, monkeypatch):
    """The app-dir store exists but cannot be opened (permissions, I/O):
    the error surfaces; the row is never written to the legacy package path,
    which a later deploy would set aside as a stray."""
    import sqlite3

    import pytest

    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_unopenable")
    fs.add("before", 3, "general", db_path=app / "logs" / "feedback.db")
    real_connect = fs.sqlite3.connect

    def failing_uri_connect(target, *a, **kw):
        if kw.get("uri"):
            raise sqlite3.OperationalError("unable to open database file")
        return real_connect(target, *a, **kw)

    monkeypatch.setattr(fs.sqlite3, "connect", failing_uri_connect)
    with pytest.raises(sqlite3.OperationalError):
        fs.add("lost?", 2, "general")
    assert not (app / "sespy_app" / "logs").exists()


class _SetupFailsConn:
    """Stands in for a connection to <app>/logs/feedback.db whose setup hits
    a disk I/O error; `then` runs first (e.g. the deploy moving logs/)."""

    def __init__(self, then=None):
        self.then = then
        self.closed = False
        self.row_factory = None

    def execute(self, *_a, **_kw):
        if self.then:
            self.then()
        raise sqlite3.OperationalError("disk I/O error")

    def close(self):
        self.closed = True


def _patch_app_open(fs, monkeypatch, fake):
    real_connect = fs.sqlite3.connect

    def connect(target, *a, **kw):
        if kw.get("uri"):
            return fake
        return real_connect(target, *a, **kw)
    monkeypatch.setattr(fs.sqlite3, "connect", connect)


def test_store_moved_during_setup_is_retried(tmp_path, monkeypatch):
    """connect() succeeded but the store moved before PRAGMA/schema: the
    failed connection is closed and the call follows the moved store."""
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_setup_race")
    fs.add("before", 3, "general", db_path=app / "logs" / "feedback.db")
    fake = _SetupFailsConn(then=lambda: (app / "logs").rename(app / "sespy_app" / "logs"))
    _patch_app_open(fs, monkeypatch, fake)
    fs.add("during move", 4, "general")
    assert fake.closed
    assert not (app / "logs").exists()
    monkeypatch.undo()
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    assert [r["message"] for r in fs.list_entries()] == ["during move", "before"]


def test_setup_failure_with_store_present_raises(tmp_path, monkeypatch):
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    app = tmp_path / "app"
    fs = _load_copy(app, "fs_setup_fail")
    fs.add("before", 3, "general", db_path=app / "logs" / "feedback.db")
    fake = _SetupFailsConn()
    _patch_app_open(fs, monkeypatch, fake)
    with pytest.raises(sqlite3.OperationalError):
        fs.add("x", 1, "bug")
    assert fake.closed
    assert not (app / "sespy_app" / "logs").exists(), "diverted into the legacy path"

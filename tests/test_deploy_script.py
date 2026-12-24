"""Behavioural tests for deploy/deploy.sh (K1 Task 17; library split Task 6).

The script runs for real, under bash, against a fake server tree in a temp
dir: ``ssh`` and ``scp`` are stubs on PATH that execute locally (``ssh`` runs
its remote command with bash, ``scp`` strips ``fake@host:`` and runs
``cp -r``), so the assertions are about real file-system state. There is no
network: the stubs are verified to shadow the real ssh/scp before any run.

Two trees are faked per test: the app checkout (``repo``, built from this
repo's files) and the pinned SESPy library checkout (``lib``, a real git repo
tagged ``v<PIN>``, where PIN comes from this repo's pyproject direct
reference). The deploy vendors ``lib/sespy`` beside the app's ``sespy_app``.

The fake server starts empty, in the OLD layout (``sespy/`` is the monolith
with ``modules/`` and the server-owned ``logs/feedback.db``) for the cutover
tests, or in the NEW layout (``sespy/`` library + ``sespy_app/`` holding
``logs/``) for the repeat-deploy tests.

The temp repo has NO ``deploy/config.env`` (the real one would be sourced
after the env and point the run at the production host); only
test_skip_var_in_config_env_is_ignored and test_rollback_exports_app_config_env
write one, each inside its own temp repo.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sespy  # noqa: E402
from sespy import r_kb  # noqa: E402

from sespy_app.kb_reads import LAGUNA_R_DATA_DIR  # noqa: E402

# The library's sespy/ package, and its checkout's tests/parity (check_live.py
# lives in a library checkout, not in an installed wheel).
LIB_SRC = Path(sespy.__file__).resolve().parent
LIB_PARITY = LIB_SRC.parent / "tests" / "parity"
if (LIB_PARITY / "check_live.py").is_file():
    sys.path.insert(0, str(LIB_PARITY))

_PIN_MATCH = re.search(r"@v(\d+\.\d+\.\d+)", (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
if not _PIN_MATCH:
    pytest.skip("TEMP: sespy pinned to a commit, not a tag", allow_module_level=True)
PIN = _PIN_MATCH.group(1)

BASH = shutil.which("bash")
GIT = shutil.which("git")
pytestmark = pytest.mark.skipif(BASH is None or GIT is None, reason="bash and git are needed")

SERVER = "fake@host"
OVERRIDE_NAMES = ["ses_knowledge_db.json", "country_governance_db.json"]
SAFE = re.compile(r"^/[A-Za-z0-9._/@+-]+$")


def _check_live():
    return pytest.importorskip("check_live", reason="needs a library checkout with tests/parity/check_live.py")


def _posix(p: Path | str) -> str:
    # cygpath exists only in Git Bash / Cygwin; on Linux CI the path is
    # already POSIX. Same fallback as deploy.sh's native_path().
    out = subprocess.run(
        [BASH, "-c",
         'if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf "%s" "$1"; fi',
         "_", str(p)],
        capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _native(posix: str) -> str:
    """What deploy.sh's native_path() hands python for a POSIX path."""
    out = subprocess.run(
        [BASH, "-c",
         'if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf "%s" "$1"; fi',
         "_", posix],
        capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _copy_lf(src: Path, dst: Path) -> None:
    """Copy as bytes with CRLF -> LF (the committed blob is LF; a Windows
    checkout may hold CRLF, which bash cannot run)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))


_GIT_CFG = ["-c", "user.name=deploy-test", "-c", "user.email=deploy-test@example.invalid",
            "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", "-c", "core.autocrlf=false",
            "-c", "core.hooksPath=.no-hooks"]


def _git(repo: Path, *args: str) -> str:
    cp = subprocess.run([GIT, "-C", str(repo), *_GIT_CFG, *args], capture_output=True, text=True)
    assert cp.returncode == 0, (args, cp.stdout, cp.stderr)
    return cp.stdout


def _build_lib(path: Path, pin: str, *, check_live: bool = True) -> Path:
    """A fake library checkout: a git repo tagged v<pin> with sespy/__init__.py,
    the shipped r_kb data the pre-flight reads and a stub check_live.py."""
    _write_lf(path / "sespy" / "__init__.py", f'"""fake sespy library"""\n\n__version__ = "{pin}"\n')
    dst = path / "sespy" / "data" / "r_kb"
    dst.mkdir(parents=True, exist_ok=True)
    for src in (LIB_SRC / "data" / "r_kb").iterdir():
        if src.is_file():
            shutil.copyfile(src, dst / src.name)
    _write_lf(path / ".gitignore", "logs/\n__pycache__/\n")
    if check_live:
        _write_lf(path / "tests" / "parity" / "check_live.py", "# executed via the SESPY_PY stub\n")
    if (LIB_PARITY / "r_sync.json").is_file():
        _copy_lf(LIB_PARITY / "r_sync.json", path / "tests" / "parity" / "r_sync.json")
    _git(path, "init", "-q")
    _git(path, "config", "core.autocrlf", "false")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", f"library {pin}")
    _git(path, "tag", f"v{pin}")
    # A git-ignored local runtime DB: the tree stays clean, but the stage must
    # still strip it (it must never ship).
    _write_lf(path / "sespy" / "logs" / "local.db", "LOCAL-LIB-DB")
    return path


STUB_SSH = """#!/usr/bin/bash
cmd="${@: -1}"
printf 'ssh %s\\n' "${cmd//$'\\n'/ }" >> "$STUB_LOG"
# fault injection: fail the remote command that contains $STUB_SSH_FAIL
if [ -n "${STUB_SSH_FAIL:-}" ] && [[ "$cmd" == *"$STUB_SSH_FAIL"* ]]; then
  exit "${STUB_SSH_FAIL_RC:-255}"
fi
exec /usr/bin/bash -c "${STUB_SSH_PRELUDE:-}"$'\\n'"$cmd"
"""

STUB_SCP = """#!/usr/bin/bash
printf 'scp %s\\n' "$*" >> "$STUB_LOG"
args=()
for a in "$@"; do
  case "$a" in -*) continue ;; esac
  args+=("${a#fake@host:}")
done
exec cp -r "${args[@]}"
"""

STUB_SUDO = """#!/usr/bin/bash
printf 'sudo %s\\n' "$*" >> "$STUB_LOG"
if [ "${STUB_SUDO_OK:-}" = 1 ] && [ "$1 $2 $3" = "-n -u shiny" ]; then
  shift 3
  exec "$@"
fi
exit 1
"""

# SESPY_PY stub: prints the allow-listed names with CRLF (as Windows python
# does) and snapshots .live at call time ($STAGE is gone when the test asserts).
STUB_CHECK_LIVE = """#!/usr/bin/bash
printf 'check_live %s\\n' "$*" >> "$STUB_LOG"
printf 'pythonpath %s\\n' "${PYTHONPATH:-}" >> "$STUB_LOG"
for a in "$@"; do
  if [ "$a" = --print-override-names ]; then
    [ "${STUB_NO_NAMES:-}" = 1 ] && exit 0
    printf 'ses_knowledge_db.json\\r\\ncountry_governance_db.json\\r\\n'
    exit 0
  fi
done
prev=""
for a in "$@"; do
  if [ "$prev" = --live ]; then
    rm -rf "$STUB_DIR/seen_live"
    if command -v cygpath >/dev/null 2>&1; then a="$(cygpath -u "$a")"; fi
    cp -r "$a" "$STUB_DIR/seen_live"
  fi
  prev="$a"
done
exit "${STUB_EXIT:-0}"
"""


class Fake:
    def __init__(self, base: Path, lib_template: Path):
        base = base.resolve()
        self.base = base
        self.repo = base / "repo"
        self.lib = base / "lib"
        self.server = base / "server"
        self.app = self.server / "app"
        self.live_dir = self.server / "marinesabres" / "data"
        self.stubs = base / "stubs"
        self.log = base / "stub.log"
        self._build_repo()
        shutil.copytree(lib_template, self.lib)
        self._build_stubs()
        self.app_posix = _posix(self.app)
        self.lib_posix = _posix(self.lib)
        self.live_posix = _posix(self.live_dir)
        assert SAFE.match(self.app_posix), f"temp path unusable for the test: {self.app_posix}"
        self.env = self._env()
        self._assert_stubs_shadow()

    # -- setup ---------------------------------------------------------
    def _build_repo(self) -> None:
        r = self.repo
        _copy_lf(ROOT / "deploy" / "deploy.sh", r / "deploy" / "deploy.sh")
        _copy_lf(ROOT / "pyproject.toml", r / "pyproject.toml")
        _write_lf(r / "app.py", "print('app')\n")
        _write_lf(r / "sespy_app" / "__init__.py", '__version__ = "1.0.0"\n')
        # a local runtime DB that must never ship
        _write_lf(r / "sespy_app" / "logs" / "local.db", "LOCAL-DEV-DB")
        _write_lf(r / "docs" / "MANUAL.md", "# Manual\n")
        (r / "docs" / "screenshots").mkdir(parents=True, exist_ok=True)
        assert not (r / "deploy" / "config.env").exists()

    def _build_stubs(self) -> None:
        for name, body in (("ssh", STUB_SSH), ("scp", STUB_SCP), ("sudo", STUB_SUDO),
                           ("fake_check_live", STUB_CHECK_LIVE)):
            _write_lf(self.stubs / name, body)
            # A shebang alone does not make a file runnable on POSIX (Git Bash
            # on Windows ignores the mode, which hid this locally).
            (self.stubs / name).chmod(0o755)

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        for k in ("DEPLOY_REPO_ROOT", "DEPLOY_LIBRARY_ROOT", "DEPLOY_MOSAIC_DIR", "DEPLOY_SUDO_TEST",
                  "SESPY_SKIP_LIVE_CHECK", "STUB_EXIT", "SESPY_R_DATA_DIR", "MONOLITH_ROOT",
                  "DEPLOY_STORE_MIGRATE_MIN_AGE_MIN", "SESPY_FEEDBACK_DB"):
            env.pop(k, None)
        env.update(
            DEPLOY_SERVER=SERVER,
            DEPLOY_DIR=self.app_posix,
            DEPLOY_LIBRARY_ROOT=self.lib_posix,
            SESPY_PY="fake_check_live",
            STUB_LOG=_posix(self.log),
            STUB_DIR=_posix(self.stubs),
            PATH=str(self.stubs) + os.pathsep + env.get("PATH", ""),
        )
        return env

    def _assert_stubs_shadow(self) -> None:
        out = subprocess.run([BASH, "-c", "command -v ssh scp sudo fake_check_live"],
                             env=self.env, capture_output=True, text=True)
        found = out.stdout.split()
        want = _posix(self.stubs)
        assert len(found) == 4 and all(f.startswith(want + "/") for f in found), (
            f"stubs do not shadow the real tools; refusing to run deploy.sh: {found}")

    # -- server state ----------------------------------------------------
    def put(self, rel: str, data: bytes | str = b"x") -> Path:
        p = self.app / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)
        return p

    def old_layout(self, db: bytes | None = None, wal: bytes | None = None) -> None:
        """Pre-split server: sespy/ is the monolith and owns logs/."""
        self.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
        self.put("sespy/modules/legacy_view.py", "monolith UI")
        if db is not None:
            self.put("sespy/logs/feedback.db", db)
        if wal is not None:
            self.put("sespy/logs/feedback.db-wal", wal)

    def new_layout(self, db: bytes | None = None, wal: bytes | None = None) -> None:
        """Post-cutover server: sespy/ is the library, sespy_app/ owns logs/."""
        self.put("sespy/__init__.py", '__version__ = "1.17.9"\n')
        self.put("sespy_app/__init__.py", '__version__ = "0.9.0"\n')
        if db is not None:
            self.put("sespy_app/logs/feedback.db", db)
        if wal is not None:
            self.put("sespy_app/logs/feedback.db-wal", wal)

    def settings(self, text: str) -> None:
        self.put("server_settings.env", text)

    def live_files(self, names=OVERRIDE_NAMES, version_info: bool = True) -> None:
        self.live_dir.mkdir(parents=True, exist_ok=True)
        for n in names:
            (self.live_dir / n).write_text("{}", encoding="utf-8")
        if version_info:
            (self.live_dir.parent / "VERSION_INFO.json").write_text('{"version": "1.35.6"}')

    def settings_on(self, **kw) -> None:
        self.live_files(**kw)
        self.settings(f"SESPY_R_DATA_DIR={self.live_posix}\n")

    # -- run ---------------------------------------------------------------
    def run(self, *args: str, _prelude: str = "", _script: str = "deploy.sh",
            _drop: tuple[str, ...] = (), **env: str) -> subprocess.CompletedProcess:
        """`_prelude` runs in bash before exec'ing the script (e.g. to export a
        set-but-empty variable, which a Windows env block may not carry).
        `_script` names the deploy/ script to run; `_drop` removes env keys."""
        e = dict(self.env)
        e.update(env)
        for k in _drop:
            e.pop(k, None)
        script = _posix(self.repo / "deploy" / _script)
        cmd = ([BASH, "-c", _prelude + '\nexec "$BASH" "$0" "$@"', script, *args]
               if _prelude else [BASH, script, *args])
        cp = subprocess.run(cmd, env=e, capture_output=True, text=True, timeout=180)
        self.out = cp.stdout + cp.stderr
        return cp

    def log_lines(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()

    def calls(self, kind: str) -> list[str]:
        return [ln for ln in self.log_lines() if ln.startswith(kind + " ")]

    def check_calls(self) -> list[str]:
        """check_live calls other than --print-override-names."""
        return [c for c in self.calls("check_live") if "--print-override-names" not in c]

    def fetch_scps(self) -> list[str]:
        return [c for c in self.calls("scp") if f"{SERVER}:" in c.split()[2]]

    def incoming_scps(self) -> list[str]:
        return [c for c in self.calls("scp") if c.split()[-1].endswith(".incoming")]

    @property
    def seen_live(self) -> Path:
        return self.stubs / "seen_live"


@pytest.fixture(scope="module")
def lib_template(tmp_path_factory) -> Path:
    return _build_lib(tmp_path_factory.mktemp("libtpl").resolve() / "lib", PIN)


@pytest.fixture
def make_fake(tmp_path, lib_template):
    counter = iter(range(100))

    def _make() -> Fake:
        return Fake(tmp_path / f"f{next(counter)}", lib_template)
    return _make


@pytest.fixture
def fake(make_fake) -> Fake:
    return make_fake()


def _ok(cp: subprocess.CompletedProcess, fake: Fake) -> None:
    assert cp.returncode == 0, fake.out


def _rescued(fake: Fake) -> list[Path]:
    return sorted(p for p in fake.app.iterdir() if p.name.startswith("logs.rescued-"))


SWAP_APP = "mv -T sespy_app.incoming sespy_app"
SWAP_LIB = "mv -T sespy.incoming sespy"
SWAP_APP_PY = "mv -f app.py.incoming app.py"


def _swap_cmd(fake: Fake) -> str:
    cmds = [c for c in fake.calls("ssh") if SWAP_APP in c or SWAP_LIB in c]
    assert len(cmds) == 1, cmds
    return cmds[0]


# ---------------------------------------------------------------------------
def test_bash_syntax(fake):
    cp = subprocess.run([BASH, "-n", _posix(fake.repo / "deploy" / "deploy.sh")],
                        capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr


def test_first_deploy_without_existing_sespy(fake):
    assert not fake.app.exists()
    _ok(fake.run(), fake)
    assert (fake.app / "sespy" / "__init__.py").read_text() == (fake.lib / "sespy" / "__init__.py").read_text()
    assert (fake.app / "sespy" / "data" / "r_kb" / "manifest.json").is_file()
    assert (fake.app / "sespy_app" / "__init__.py").is_file()
    for leftover in ("sespy.old", "sespy.incoming", "sespy_app.old", "sespy_app.incoming"):
        assert not (fake.app / leftover).exists(), leftover
    assert not (fake.app / "sespy" / "logs").exists(), "the library's local logs must never ship"
    assert not (fake.app / "sespy_app" / "logs").exists(), "the app's local logs must never ship"
    assert (fake.app / "app.py").read_text() == "print('app')\n"
    assert not (fake.app / "app.py.incoming").exists()
    assert (fake.app / "docs" / "MANUAL.md").is_file()
    assert (fake.app / "restart.txt").is_file()


def test_uses_incoming_swap(fake):
    fake.new_layout()
    fake.put("sespy/old_module.py", "old")
    fake.put("sespy_app/old_view.py", "old")
    _ok(fake.run(), fake)
    targets = sorted(c.split()[-1] for c in fake.incoming_scps())
    assert targets == [f"{SERVER}:{fake.app_posix}/app.py.incoming",
                       f"{SERVER}:{fake.app_posix}/sespy.incoming",
                       f"{SERVER}:{fake.app_posix}/sespy_app.incoming"]
    swap = _swap_cmd(fake)
    assert SWAP_APP in swap and SWAP_LIB in swap
    assert not (fake.app / "sespy" / "old_module.py").exists()
    assert not (fake.app / "sespy_app" / "old_view.py").exists()


def test_app_py_uploaded_after_swap(fake):
    """app.py goes up as app.py.incoming before any rename and is renamed
    inside the swap chain, after both package pairs; the later glob scp of
    the other runtime items never carries app.py or a package."""
    fake.put("app.py", "print('old app')\n")
    _ok(fake.run(), fake)
    lines = fake.log_lines()
    i_app_in = next(i for i, ln in enumerate(lines)
                    if ln.startswith("scp ") and ln.endswith(f"{SERVER}:{fake.app_posix}/app.py.incoming"))
    i_swap = next(i for i, ln in enumerate(lines)
                  if ln.startswith("ssh ") and SWAP_LIB in ln)
    assert i_app_in < i_swap
    swap = lines[i_swap]
    assert swap.index(SWAP_APP) < swap.index(SWAP_LIB) < swap.index(SWAP_APP_PY)
    others = [ln for i, ln in enumerate(lines) if i > i_swap and ln.startswith("scp ")]
    assert others, "the other runtime items are still uploaded"
    for ln in others:
        assert not any(a.endswith(("/app.py", "/sespy", "/sespy_app")) for a in ln.split()), (
            "app.py, sespy and sespy_app must be excluded from the glob scp")
    assert (fake.app / "app.py").read_text() == "print('app')\n"
    assert not (fake.app / "app.py.incoming").exists()


def test_logs_moved_into_incoming_before_swap(fake):
    payload = bytes(range(256)) * 7
    fake.new_layout(db=payload)
    fake.put("sespy_app/old_view.py", "old")
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy_app" / "old_view.py").exists()
    assert not (fake.app / "sespy_app" / "logs" / "local.db").exists(), "local logs must never ship"
    assert not (fake.app / "sespy_app" / "logs" / "logs").exists()
    assert not (fake.app / "sespy" / "logs").exists()
    swap = _swap_cmd(fake)
    assert swap.index("mv -T sespy_app/logs sespy_app.incoming/logs") < swap.index(SWAP_APP)


def test_recovers_interrupted_swap(fake):
    """The swap died between the two sespy_app renames."""
    payload = b"FEEDBACK-OLD-" * 50
    fake.put("sespy/__init__.py", "library")
    fake.put("sespy_app.old/logs/feedback.db", payload)
    fake.put("sespy_app.old/stale.py", "old")
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy_app.old").exists()
    assert not (fake.app / "sespy_app" / "stale.py").exists()
    assert _rescued(fake) == []


def test_recovers_pre_cutover_interrupted_swap(fake):
    """The OLD script died between its two sespy renames (no sespy_app yet):
    the monolith comes back, then the cutover moves its logs."""
    payload = b"FEEDBACK-PRECUT-" * 50
    fake.put("sespy.old/logs/feedback.db", payload)
    fake.put("sespy.old/modules/x.py", "old")
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / "sespy" / "modules").exists()
    assert not (fake.app / "sespy.old").exists()
    assert _rescued(fake) == []


def test_recovers_logs_left_in_incoming(fake):
    """Died after logs moved into sespy_app.incoming but before the swap: the
    prologue must rescue them before it wipes sespy_app.incoming."""
    payload = b"FEEDBACK-INCOMING-" * 40
    fake.new_layout()
    fake.put("sespy_app.incoming/logs/feedback.db", payload)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy_app.incoming").exists()


def test_recovers_cutover_logs_left_in_incoming(fake):
    """The cutover died after sespy/logs moved into sespy_app.incoming: with
    no sespy_app/ yet the logs return to sespy/logs (the old layout, intact;
    never a bare sespy_app/ MosaicSES would import), and the rerun migrates."""
    payload = b"FEEDBACK-CUTOVER-" * 40
    fake.old_layout()
    fake.put("sespy_app.incoming/logs/feedback.db", payload)
    fake.put("sespy_app.incoming/__init__.py", "half uploaded")
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / "sespy_app.incoming").exists()
    # The swap's undo path also names rescue_logs; only step 3 clears all four.
    prologue = [c for c in fake.calls("ssh")
                if "rm -rf sespy_app.old sespy_app.incoming sespy.old sespy.incoming" in c]
    assert len(prologue) == 1
    assert "rescue_logs sespy_app.incoming" in prologue[0]


def test_recovers_pre_cutover_logs_left_in_incoming(fake):
    """The OLD script died after moving sespy/logs into sespy.incoming."""
    payload = b"FEEDBACK-OLD-INCOMING-" * 40
    fake.old_layout()
    fake.put("sespy.incoming/logs/feedback.db", payload)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / "sespy.incoming").exists()


def test_recovers_logs_when_swap_died_between_moves(fake):
    """sespy_app -> sespy_app.old done, incoming (holding logs) not yet renamed."""
    payload = b"FEEDBACK-MIDSWAP-" * 40
    fake.put("sespy/__init__.py", "library")
    fake.put("sespy_app.old/__init__.py", "old")
    fake.put("sespy_app.incoming/logs/feedback.db", payload)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy_app.old").exists()
    assert not (fake.app / "sespy_app.incoming").exists()


def test_recovers_deploy_keep_logs(fake):
    payload = b"FEEDBACK-KEEP-" * 30
    fake.put(".deploy-keep/logs/feedback.db", payload)
    fake.put("sespy/__init__.py", "half-deployed by the old script")
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == payload
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / ".deploy-keep").exists()


def test_incoming_removed_before_upload(fake):
    fake.put("sespy.incoming/x", "leftover")
    fake.put("sespy_app.incoming/x", "leftover")
    _ok(fake.run(), fake)
    for pkg in ("sespy", "sespy_app"):
        assert not (fake.app / f"{pkg}.incoming").exists()
        assert not (fake.app / pkg / "x").exists()
        assert not (fake.app / pkg / pkg).exists(), "upload nested into a leftover dir"
        assert (fake.app / pkg / "__init__.py").is_file()


def test_settings_file_created_only_if_absent_with_0644(make_fake):
    existing = make_fake()
    original = b"SESPY_R_DATA_DIR=off\r\n# hand-edited, keep\r\n"
    existing.put("server_settings.env", original)
    _ok(existing.run(), existing)
    assert (existing.app / "server_settings.env").read_bytes() == original

    fresh = make_fake()
    _ok(fresh.run(), fresh)
    created = (fresh.app / "server_settings.env").read_bytes()
    assert created == b"SESPY_R_DATA_DIR=/srv/shiny-server/marinesabres/data\n"
    # NTFS under MSYS cannot show Unix modes (stat reports 644 whatever chmod
    # did), so the 0644 contract is asserted on the remote command instead.
    # chmod sits outside the creation branch: an existing file is chmodded too.
    final = fresh.calls("ssh")[-1]
    assert "umask 022" in final and "[ ! -e " in final
    create_branch, after = final.split(" fi ", 1)
    assert "chmod 0644" not in create_branch and "chmod 0644" in after
    assert "chmod 0644" in existing.calls("ssh")[-1]


def test_settings_off_skips_fetch(fake):
    fake.live_files()
    fake.settings("SESPY_R_DATA_DIR=OFF\n")
    _ok(fake.run(), fake)
    assert fake.fetch_scps() == []
    checks = fake.check_calls()
    assert len(checks) == 1 and "--stage" in checks[0]
    assert "--live" not in checks[0] and "--perms" not in checks[0]
    assert not any("--print-override-names" in c for c in fake.calls("check_live"))


def test_fetch_failure_recorded_not_fatal(fake):
    fake.settings_on(names=["ses_knowledge_db.json"], version_info=False)
    _ok(fake.run(), fake)
    checks = fake.check_calls()
    assert len(checks) == 1 and "--live" in checks[0] and "--perms" in checks[0]
    missing = (fake.seen_live / "missing.txt").read_text().splitlines()
    assert missing == ["country_governance_db.json"]  # absent VERSION_INFO.json is not recorded
    assert (fake.seen_live / "ses_knowledge_db.json").is_file()
    perms = (fake.seen_live / "perms.txt").read_text().splitlines()
    assert any(ln.startswith("stat ") and ln.endswith(f"{fake.live_posix}/ses_knowledge_db.json")
               for ln in perms)
    assert any(ln.startswith("stat ") and ln.endswith(f" {fake.live_posix}") for ln in perms)
    assert any(ln.startswith("stat ") and ln.endswith(" /") for ln in perms)
    assert (fake.app / "sespy" / "__init__.py").is_file(), "the run continued to the upload"


def test_version_info_fetched_from_parent(fake):
    fake.settings_on()
    _ok(fake.run(), fake)
    assert (fake.seen_live / "VERSION_INFO.json").is_file()
    assert not (fake.seen_live / "missing.txt").exists()


def test_check_live_nonzero_aborts_before_upload(fake):
    fake.old_layout(db=b"DB")
    fake.put("sespy/marker.py", "live code")
    fake.settings_on()
    cp = fake.run(STUB_EXIT="2")
    assert cp.returncode == 2, fake.out
    assert fake.incoming_scps() == []
    assert not any("mv -T sespy" in c for c in fake.calls("ssh"))
    assert (fake.app / "sespy" / "marker.py").read_text() == "live code"
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == b"DB"
    assert not (fake.app / "sespy_app").exists()
    assert not (fake.app / "restart.txt").exists()


def test_rollback_passes_warn_only(make_fake):
    f1 = make_fake()
    f1.settings_on()
    _ok(f1.run("--rollback"), f1)
    checks = f1.check_calls()
    assert len(checks) == 1 and "--warn-only" in checks[0]

    f2 = make_fake()  # a normal deploy does not pass it
    _ok(f2.run(), f2)
    assert "--warn-only" not in f2.check_calls()[0]

    f3 = make_fake()  # rollback is never gated, even by a failing check
    cp = f3.run("--rollback", STUB_EXIT="2")
    assert cp.returncode == 0, f3.out
    assert (f3.app / "sespy" / "__init__.py").is_file()


def test_skip_env_var_guards_check_live_call(fake):
    fake.settings_on()
    _ok(fake.run(SESPY_SKIP_LIVE_CHECK="hotfix 42, R server down"), fake)
    assert fake.calls("check_live") == []
    assert fake.fetch_scps() == []
    assert "skipping live check: hotfix 42, R server down" in fake.out
    assert (fake.app / "sespy" / "__init__.py").is_file()


def test_override_names_from_check_live(fake):
    fake.settings_on()
    _ok(fake.run(), fake)
    assert any("--print-override-names" in c for c in fake.calls("check_live"))
    fetched = [c.split()[2] for c in fake.fetch_scps()]
    prefix = f"{SERVER}:{fake.live_posix}/"
    names = [f[len(prefix):] for f in fetched if f.startswith(prefix)]
    assert names == OVERRIDE_NAMES  # exactly the printed names, CR stripped, in order
    assert sorted(p.name for p in fake.seen_live.iterdir()) == sorted(
        [*OVERRIDE_NAMES, "VERSION_INFO.json", "perms.txt"])
    assert OVERRIDE_NAMES == [r.name for r in r_kb.ALLOW_LIST if r.override]


def test_outputs_fit_the_real_check_live_contract(fake):
    """The stub stands in for check_live; check the argv and perms.txt that
    deploy.sh produced against the REAL parser and perms reader."""
    check_live = _check_live()
    fake.settings_on()
    _ok(fake.run(), fake)
    argv = fake.check_calls()[0].split()[2:]  # drop "check_live" and the script path
    args = check_live.build_parser().parse_args(argv)
    assert args.stage and args.live and args.perms and not args.warn_only
    problems = check_live.check_perms((fake.seen_live / "perms.txt").read_text())
    # mode/owner verdicts are meaningless on MSYS; every path must have its line
    assert not [p for p in problems if "no permission line" in p or "no stat line" in p], problems


def test_mosaic_restart_conditional(make_fake):
    with_mosaic = make_fake()
    mosaic = with_mosaic.server / "mosaic"
    mosaic.mkdir(parents=True)
    _ok(with_mosaic.run(DEPLOY_MOSAIC_DIR=_posix(mosaic)), with_mosaic)
    assert (mosaic / "restart.txt").is_file()
    assert (with_mosaic.app / "restart.txt").is_file()

    without = make_fake()
    mosaic2 = without.server / "mosaic"
    mosaic2.mkdir(parents=True)
    _ok(without.run(), without)
    assert not (mosaic2 / "restart.txt").exists()
    assert not any("/mosaic/restart.txt" in c for c in without.calls("ssh"))
    assert sum(c.count("restart.txt") for c in without.calls("ssh")) == 1


def test_gitignore_has_server_settings():
    lines = [ln.strip() for ln in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "server_settings.env" in lines


def test_config_example_documents_optional_settings():
    text = (ROOT / "deploy" / "config.env.example").read_text(encoding="utf-8")
    for key in ("DEPLOY_LIBRARY_ROOT", "DEPLOY_MOSAIC_DIR", "DEPLOY_REPO_ROOT", "DEPLOY_SUDO_TEST"):
        assert key in text


def test_absent_check_live_skips_fetch_and_check(fake):
    lib = _build_lib(fake.base / "lib_without_check_live", PIN, check_live=False)
    fake.settings_on()
    _ok(fake.run(DEPLOY_LIBRARY_ROOT=_posix(lib)), fake)
    assert fake.calls("check_live") == []
    assert fake.fetch_scps() == []
    assert "check_live.py is absent" in fake.out
    assert (fake.app / "sespy" / "__init__.py").is_file()


def test_unreadable_settings_aborts_unless_rollback(make_fake):
    f1 = make_fake()
    (f1.app / "server_settings.env").mkdir(parents=True)  # exists, but cat fails
    f1.live_files()
    cp = f1.run()
    assert cp.returncode != 0
    assert "cannot be read" in f1.out
    assert not (f1.app / "sespy").exists()
    assert f1.check_calls() == []

    f2 = make_fake()
    (f2.app / "server_settings.env").mkdir(parents=True)
    cp = f2.run("--rollback")
    assert cp.returncode == 0, f2.out
    checks = f2.check_calls()
    assert len(checks) == 1 and "--warn-only" in checks[0] and "--live" not in checks[0]
    assert (f2.app / "sespy" / "__init__.py").is_file()


@pytest.mark.parametrize("value", ["/srv/a b", "'/srv/quoted'", "relative/dir", "/srv/dätä"])
def test_unsafe_settings_dir_is_fetch_failure(fake, value):
    fake.settings(f"SESPY_R_DATA_DIR={value}\n")
    cp = fake.run()
    assert cp.returncode == 0, fake.out  # the stub check passes; the real one blocks on missing.txt
    assert fake.fetch_scps() == []
    assert not any("stat -c" in c for c in fake.calls("ssh"))
    assert (fake.seen_live / "missing.txt").read_text().splitlines() == OVERRIDE_NAMES
    assert "--live" in fake.check_calls()[0]


def test_sudo_test_only_when_enabled(make_fake):
    plain = make_fake()
    plain.settings_on()
    _ok(plain.run(), plain)
    assert not any("sudo -n" in c for c in plain.calls("ssh"))
    assert plain.calls("sudo") == []

    sudo = make_fake()
    sudo.settings_on()
    _ok(sudo.run(DEPLOY_SUDO_TEST="1"), sudo)
    assert any("sudo -n -u shiny true" in c for c in sudo.calls("ssh"))
    assert sudo.calls("sudo") == ["sudo -n -u shiny true"]  # tried once, then stat fallback
    perms = (sudo.seen_live / "perms.txt").read_text().splitlines()
    assert perms and all(ln.startswith("stat ") for ln in perms)


def test_sudo_test_success_lines_accepted_by_check_live(fake):
    check_live = _check_live()
    fake.settings_on()
    _ok(fake.run(DEPLOY_SUDO_TEST="1", STUB_SUDO_OK="1"), fake)
    perms = (fake.seen_live / "perms.txt").read_text().splitlines()
    assert perms == [f"sudo-test {fake.live_posix}/{n} ok" for n in OVERRIDE_NAMES]
    assert check_live.check_perms("\n".join(perms)) == []


def _symlink_or_skip(target: Path, link: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError) as exc:  # Windows without the privilege
        pytest.skip(f"cannot create symlinks here: {exc}")


def _symlinked_live(fake: Fake, where: str) -> None:
    """Live files whose permissions stat cannot vouch for: one file, or the
    live directory itself, is a symlink to a real path elsewhere."""
    real = fake.server / "real" / "data"
    real.mkdir(parents=True)
    for n in OVERRIDE_NAMES:
        (real / n).write_text("{}", encoding="utf-8")
    if where == "file":
        fake.live_files()
        target = fake.live_dir / OVERRIDE_NAMES[0]
        target.unlink()
        _symlink_or_skip(real / OVERRIDE_NAMES[0], target)
    else:
        fake.live_dir.parent.mkdir(parents=True, exist_ok=True)
        (fake.live_dir.parent / "VERSION_INFO.json").write_text('{"version": "1.35.6"}')
        _symlink_or_skip(real, fake.live_dir)
    fake.settings(f"SESPY_R_DATA_DIR={fake.live_posix}\n")


@pytest.mark.parametrize("where", ["file", "dir"])
def test_symlinked_live_path_aborts_before_upload(fake, where):
    """GNU stat reports a link, not its target, so a readable-looking link
    could pass while user shiny cannot reach the target (razinkele/SESPy#35).
    Without a real read check (DEPLOY_SUDO_TEST) the pre-flight refuses."""
    fake.new_layout(db=b"DB")
    _symlinked_live(fake, where)
    cp = fake.run()
    assert cp.returncode == 2, fake.out
    assert "symlink" in fake.out and "DEPLOY_SUDO_TEST=1" in fake.out, fake.out
    assert fake.incoming_scps() == [], "uploaded despite the symlink"
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"


def test_symlinked_live_path_only_warns_under_rollback(fake):
    fake.new_layout(db=b"DB")
    _symlinked_live(fake, "file")
    _ok(fake.run("--rollback"), fake)
    assert "symlink" in fake.out and "WARNING" in fake.out, fake.out


def test_symlinked_live_path_passes_with_sudo_read_test(fake):
    """A real read as user shiny follows the link, so it is accepted."""
    fake.new_layout(db=b"DB")
    _symlinked_live(fake, "file")
    _ok(fake.run(DEPLOY_SUDO_TEST="1", STUB_SUDO_OK="1"), fake)


def test_perms_stat_follows_links(fake):
    """stat -L: the mode reported is the target's, never the link's 777."""
    fake.settings_on()
    _ok(fake.run(), fake)
    assert any("stat -L -c" in c for c in fake.calls("ssh"))


def test_repo_root_override_deploys_other_checkout(fake):
    """Rollback mechanics, app version to app version: the CURRENT script
    deploys an older sespy-app worktree with the library tag it pins."""
    old = fake.base / "old_app"
    _write_lf(old / "app.py", "print('old app')\n")
    _write_lf(old / "sespy_app" / "__init__.py", '__version__ = "0.9.0"\n')
    _write_lf(old / "pyproject.toml",
              'dependencies = ["sespy[pdf] @ git+https://example.invalid/SESPy@v1.17.9"]\n')
    _write_lf(old / "docs" / "MANUAL.md", "# Old manual\n")
    (old / "docs" / "screenshots").mkdir(parents=True)
    old_lib = _build_lib(fake.base / "old_lib", "1.17.9")
    fake.new_layout(db=b"KEEP-ME")
    fake.settings_on()
    _ok(fake.run("--rollback", DEPLOY_REPO_ROOT=_posix(old), DEPLOY_LIBRARY_ROOT=_posix(old_lib)), fake)
    assert (fake.app / "app.py").read_text() == "print('old app')\n"
    assert (fake.app / "sespy_app" / "__init__.py").read_text() == '__version__ = "0.9.0"\n'
    assert '__version__ = "1.17.9"' in (fake.app / "sespy" / "__init__.py").read_text()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"KEEP-ME"
    checks = fake.check_calls()
    assert len(checks) == 1 and "--warn-only" in checks[0]
    assert _native(_posix(old_lib / "tests" / "parity" / "check_live.py")) in checks[0]


def test_rollback_still_validates_the_library(fake):
    old = fake.base / "old_app"
    _write_lf(old / "app.py", "print('old app')\n")
    _write_lf(old / "sespy_app" / "__init__.py", '__version__ = "0.9.0"\n')
    _write_lf(old / "pyproject.toml", 'dependencies = ["sespy @ git+https://example.invalid/SESPy@v1.17.9"]\n')
    cp = fake.run("--rollback", DEPLOY_REPO_ROOT=_posix(old))  # library still at v<PIN>
    assert cp.returncode != 0
    assert "v1.17.9" in fake.out
    assert fake.calls("scp") == [] and fake.calls("ssh") == []


def test_default_dir_used_when_settings_absent(fake):
    _ok(fake.run(), fake)
    fetched = [c.split()[2] for c in fake.fetch_scps()]
    assert f"{SERVER}:/srv/shiny-server/marinesabres/data/ses_knowledge_db.json" in fetched
    assert sorted((fake.seen_live / "missing.txt").read_text().splitlines()) == sorted(OVERRIDE_NAMES)


# ---------------------------------------------------------------------------
# Fix round 1: stranded logs (I1), non-blocking tail (M6), gates (M4/M5/M8),
# failing swap (M10)
# ---------------------------------------------------------------------------
def test_incoming_logs_kept_when_sespy_logs_recreated(fake):
    """Swap died after logs moved into sespy_app.incoming; a worker then
    recreated an empty sespy_app/logs. The real history must not be deleted
    with incoming."""
    real = b"REAL-HISTORY-" * 64
    fake.new_layout(db=b"NEW-EMPTY")
    fake.put("sespy_app.incoming/logs/feedback.db", real)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"NEW-EMPTY"
    rescued = _rescued(fake)
    assert len(rescued) == 1
    assert (rescued[0] / "feedback.db").read_bytes() == real
    assert "sespy_app.incoming/logs was stranded" in fake.out
    assert not (fake.app / "sespy_app.incoming").exists()


def test_old_logs_kept_when_sespy_present(make_fake):
    real = b"REAL-OLD-HISTORY-" * 64
    # sespy_app present WITH recreated logs: old logs go aside
    f1 = make_fake()
    f1.new_layout(db=b"NEW-EMPTY")
    f1.put("sespy_app.old/logs/feedback.db", real)
    _ok(f1.run(), f1)
    assert (f1.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"NEW-EMPTY"
    rescued = _rescued(f1)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == real
    assert "sespy_app.old/logs was stranded" in f1.out
    assert not (f1.app / "sespy_app.old").exists()

    # sespy_app present WITHOUT logs: old logs are restored in place
    f2 = make_fake()
    f2.new_layout()
    f2.put("sespy_app.old/logs/feedback.db", real)
    _ok(f2.run(), f2)
    assert (f2.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == real
    assert _rescued(f2) == []
    assert not (f2.app / "sespy_app.old").exists()


def test_failing_swap_step_aborts(fake):
    fake.new_layout(db=b"DB")
    fake.put("app.py", "print('old app')\n")
    cp = fake.run(STUB_SSH_FAIL=SWAP_LIB, STUB_SSH_FAIL_RC="1")
    assert cp.returncode != 0
    assert len(fake.incoming_scps()) == 3, "the run reached the swap"
    assert "the swap on" in fake.out
    assert not any(c.split()[-1].endswith("/app.py") or c.split()[-1].endswith(f"{fake.app_posix}/")
                   for c in fake.calls("scp")), "runtime items uploaded after a failed swap"
    assert (fake.app / "app.py").read_text() == "print('old app')\n", "app.py replaced by a failed swap"
    assert not (fake.app / "restart.txt").exists()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"


def _worker_recreates(pkg: str) -> str:
    """Remote prelude: right after the swap renames PKG to PKG.old, a worker
    writes feedback and recreates a non-empty PKG/logs, so the pair's second
    rename (mv -T PKG.incoming PKG) fails for real (razinkele/SESPy#37)."""
    return f'''mv() {{
  command mv "$@" || return
  if [ "$*" = "-T {pkg} {pkg}.old" ]; then
    mkdir -p {pkg}/logs && printf WORKER > {pkg}/logs/feedback.db
  fi
}}'''


def _old_release(fake: Fake) -> None:
    fake.new_layout(db=b"DB")
    fake.put("app.py", "print('old app')\n")
    fake.put("sespy/old_lib.py", "OLD")
    fake.put("sespy_app/old_app.py", "OLD")


# Remote prelude: the last step of swap_pairs (app.py) fails after both
# package pairs went in, so the undo must take BOTH new packages back out.
_APP_PY_RENAME_FAILS = """mv() {
  if [ "$*" = "-f app.py.incoming app.py" ]; then echo "mv: injected failure" >&2; return 1; fi
  command mv "$@"
}"""


def _assert_old_release_back(fake: Fake, worker_store: bool = True) -> None:
    assert (fake.app / "sespy_app" / "old_app.py").exists(), "old sespy_app not restored"
    assert "0.9.0" in (fake.app / "sespy_app" / "__init__.py").read_text()
    assert (fake.app / "sespy" / "old_lib.py").exists(), "old sespy not restored"
    assert "1.17.9" in (fake.app / "sespy" / "__init__.py").read_text()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"
    assert (fake.app / "app.py").read_text() == "print('old app')\n"
    assert not (fake.app / "restart.txt").exists()
    rescued = _rescued(fake)
    if worker_store:
        assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"WORKER", rescued
    else:
        assert rescued == [], rescued


@pytest.mark.parametrize("pkg", ["sespy", "sespy_app"])
def test_failed_second_rename_restores_previous_release(fake, pkg):
    """A pair's second rename fails (a worker recreated PKG/logs): the swap
    undoes both pairs, so the old app runs on the old library with the live
    feedback store, and the worker's stray store is kept aside."""
    _old_release(fake)
    cp = fake.run(STUB_SSH_PRELUDE=_worker_recreates(pkg))
    assert cp.returncode != 0
    assert "the swap on" in fake.out and "previous release was restored" in fake.out, fake.out
    _assert_old_release_back(fake)
    # A plain rerun then completes the deploy from that state.
    _ok(fake.run(), fake)
    assert '__version__ = "1.0.0"' in (fake.app / "sespy_app" / "__init__.py").read_text()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"
    for leftover in ("sespy_app.old", "sespy_app.incoming", "sespy.old", "sespy.incoming"):
        assert not (fake.app / leftover).exists(), leftover


def test_failed_app_py_rename_restores_both_packages(fake):
    _old_release(fake)
    cp = fake.run(STUB_SSH_PRELUDE=_APP_PY_RENAME_FAILS)
    assert cp.returncode != 0
    assert "previous release was restored" in fake.out, fake.out
    _assert_old_release_back(fake, worker_store=False)
    _ok(fake.run(), fake)
    assert '__version__ = "1.0.0"' in (fake.app / "sespy_app" / "__init__.py").read_text()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"


def test_undo_keeps_original_store_over_worker_replacement(fake):
    """A worker recreates sespy_app/logs right after the store moved into
    sespy_app.incoming; that replacement then travels into sespy_app.old.
    When the swap is undone, the ORIGINAL store must be live again and the
    replacement set aside, not the other way round (CodeRabbit, PR #8)."""
    _old_release(fake)
    prelude = """mv() {
  if [ "$*" = "-f app.py.incoming app.py" ]; then echo "mv: injected failure" >&2; return 1; fi
  command mv "$@" || return
  if [ "$*" = "-T sespy_app/logs sespy_app.incoming/logs" ]; then
    mkdir -p sespy_app/logs && printf WORKER > sespy_app/logs/feedback.db
  fi
}"""
    cp = fake.run(STUB_SSH_PRELUDE=prelude)
    assert cp.returncode == 9, fake.out
    _assert_old_release_back(fake)


def test_settings_create_failure_still_restarts(fake):
    # printf as a failing function: the settings write fails remotely
    cp = fake.run(STUB_SSH_PRELUDE="printf() { return 1; }")
    assert cp.returncode == 0, fake.out
    assert "could not create" in fake.out
    assert (fake.app / "restart.txt").is_file()


def test_mosaic_touch_failure_only_warns(fake):
    cp = fake.run(DEPLOY_MOSAIC_DIR=_posix(fake.server / "no" / "such" / "dir"))
    assert cp.returncode == 0, fake.out
    assert "could not touch" in fake.out
    assert "==> Done." in fake.out
    assert (fake.app / "restart.txt").is_file()


def test_settings_read_ssh_failure_gates_unless_rollback(make_fake):
    f1 = make_fake()
    cp = f1.run(STUB_SSH_FAIL="|| exit 4")
    assert cp.returncode == 2, f1.out
    assert not (f1.app / "sespy").exists()

    f2 = make_fake()
    cp = f2.run("--rollback", STUB_SSH_FAIL="|| exit 4")
    assert cp.returncode == 0, f2.out
    assert "could not read" in f2.out
    checks = f2.check_calls()
    assert len(checks) == 1 and "--live" not in checks[0] and "--warn-only" in checks[0]
    assert (f2.app / "sespy" / "__init__.py").is_file()


def test_empty_skip_var_counts_as_unset(fake):
    fake.settings_on()
    _ok(fake.run(_prelude="export SESPY_SKIP_LIVE_CHECK="), fake)
    assert "set but empty" in fake.out
    assert "skipping live check" not in fake.out
    assert len(fake.check_calls()) == 1


def test_skip_var_in_config_env_is_ignored(fake):
    # One of the two tests that write a config.env (the other is
    # test_rollback_exports_app_config_env), inside its own temp repo. It also
    # pins DEPLOY_LIBRARY_ROOT precedence: the env value beats config.env's
    # (so a rollback can pass an older library per run).
    _write_lf(fake.repo / "deploy" / "config.env",
              f"DEPLOY_SERVER={SERVER}\nDEPLOY_DIR={fake.app_posix}\n"
              "DEPLOY_LIBRARY_ROOT=/no/such/library\n"
              "SESPY_SKIP_LIVE_CHECK=from-config\n")
    fake.settings_on()
    _ok(fake.run(), fake)
    assert "skipping live check" not in fake.out
    assert len(fake.check_calls()) == 1


def test_no_override_names_gates_unless_rollback(make_fake):
    f1 = make_fake()
    f1.settings_on()
    cp = f1.run(STUB_NO_NAMES="1")
    assert cp.returncode == 2, f1.out
    assert "gave no names" in f1.out
    assert not (f1.app / "sespy").exists()

    f2 = make_fake()
    f2.settings_on()
    cp = f2.run("--rollback", STUB_NO_NAMES="1")
    assert cp.returncode == 0, f2.out
    assert "gave no names" in f2.out
    checks = f2.check_calls()
    assert len(checks) == 1 and "--live" not in checks[0]
    assert (f2.app / "sespy" / "__init__.py").is_file()


# ---------------------------------------------------------------------------
# Library split (Task 6): pinned library vendored, sespy_app swapped first,
# feedback.db moves to sespy_app/logs once
# ---------------------------------------------------------------------------
def _move_past_tag(lib: Path) -> None:
    _write_lf(lib / "NEWS.md", "unreleased\n")
    _git(lib, "add", "-A")
    _git(lib, "commit", "-q", "-m", "one commit past the tag")


def _make_dirty(lib: Path) -> None:
    _write_lf(lib / "sespy" / "stray.py", "# untracked, would ship with cp -R\n")


def _version_mismatch(lib: Path) -> None:
    _write_lf(lib / "sespy" / "__init__.py", '__version__ = "9.9.9"\n')
    _git(lib, "add", "-A")
    _git(lib, "commit", "-q", "-m", "wrong version")
    _git(lib, "tag", "-f", f"v{PIN}")


@pytest.mark.parametrize("breakage", [_move_past_tag, _make_dirty, _version_mismatch],
                         ids=["wrong_tag", "dirty", "version_mismatch"])
def test_library_root_must_match_pin(fake, breakage):
    fake.old_layout(db=b"DB")
    fake.settings_on()
    breakage(fake.lib)
    cp = fake.run()
    assert cp.returncode != 0, fake.out
    assert f"v{PIN}" in fake.out
    assert fake.calls("scp") == [], "nothing may be fetched or uploaded"
    assert fake.calls("ssh") == [], "the library is validated before any remote call"
    assert fake.calls("check_live") == []
    assert not (fake.app / "sespy_app").exists()
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == b"DB"


def test_library_root_unset_aborts(fake):
    cp = fake.run(DEPLOY_LIBRARY_ROOT="")
    assert cp.returncode != 0
    assert "DEPLOY_LIBRARY_ROOT" in fake.out and f"v{PIN}" in fake.out
    assert fake.calls("scp") == [] and fake.calls("ssh") == []


def test_cutover_moves_feedback_db_once(fake):
    db = b"SQLite format 3\x00" + bytes(range(256)) * 9
    wal = b"WAL-FRAMES-" * 33
    fake.old_layout(db=db, wal=wal)
    _ok(fake.run(), fake)
    logs = fake.app / "sespy_app" / "logs"
    assert (logs / "feedback.db").read_bytes() == db
    assert (logs / "feedback.db-wal").read_bytes() == wal
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / "sespy" / "modules").exists(), "the monolith is replaced by the library"
    assert _rescued(fake) == []
    swap = _swap_cmd(fake)
    assert swap.index("mv -T sespy/logs sespy_app.incoming/logs") < swap.index(SWAP_APP)

    # once: the next deploy keeps the store where it now lives
    fake.log.unlink()
    _ok(fake.run(), fake)
    assert (logs / "feedback.db").read_bytes() == db
    assert (logs / "feedback.db-wal").read_bytes() == wal
    assert not (fake.app / "sespy" / "logs").exists()
    assert _rescued(fake) == []


def test_two_feedback_dbs_abort_before_swap(fake):
    """The genuine old layout (no sespy_app/__init__.py) with a second store:
    only a human can merge them. With sespy_app/__init__.py installed it is a
    half-done cutover instead (test_half_cutover_rerun_completes)."""
    fake.old_layout(db=b"MONOLITH-DB")
    fake.put("sespy_app/logs/feedback.db", b"APP-DB")
    cp = fake.run()
    assert cp.returncode != 0
    assert "two feedback stores" in fake.out
    assert f"{fake.app_posix}/sespy/logs" in fake.out and f"{fake.app_posix}/sespy_app/logs" in fake.out
    # M5: points to the cheaper fix after a monolith rollback
    assert "rollback_to_monolith.sh --run" in fake.out and "ROLLBACK.md section B step 5" in fake.out
    assert fake.incoming_scps() == []
    assert not any(SWAP_APP in c or SWAP_LIB in c for c in fake.calls("ssh"))
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == b"MONOLITH-DB"
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"APP-DB"
    assert not (fake.app / "restart.txt").exists()


def test_swap_order_uploads_then_one_rename_chain(fake):
    fake.old_layout(db=b"DB")
    _ok(fake.run(), fake)
    lines = fake.log_lines()
    renames = ("mv -T sespy_app sespy_app.old", SWAP_APP, "mv -T sespy sespy.old", SWAP_LIB)
    i_app_in = next(i for i, ln in enumerate(lines)
                    if ln.startswith("scp ") and ln.endswith(f"{SERVER}:{fake.app_posix}/sespy_app.incoming"))
    i_lib_in = next(i for i, ln in enumerate(lines)
                    if ln.startswith("scp ") and ln.endswith(f"{SERVER}:{fake.app_posix}/sespy.incoming"))
    i_first_rename = next(i for i, ln in enumerate(lines)
                          if ln.startswith("ssh ") and any(r in ln for r in renames))
    assert i_app_in < i_first_rename and i_lib_in < i_first_rename
    chain = lines[i_first_rename]
    positions = [chain.index(r) for r in renames]
    assert positions == sorted(positions), "sespy_app pair first, then the sespy pair"
    assert sum(any(r in ln for r in renames) for ln in lines if ln.startswith("ssh ")) == 1, (
        "both rename pairs sit in one ssh command")
    i_app_py_in = next(i for i, ln in enumerate(lines)
                       if ln.startswith("scp ") and ln.endswith(f"{SERVER}:{fake.app_posix}/app.py.incoming"))
    assert i_app_py_in < i_first_rename, "app.py.incoming is uploaded before the first rename"
    assert chain.index(SWAP_LIB) < chain.index(SWAP_APP_PY), "app.py is renamed after both pairs"
    assert sum(SWAP_APP_PY in ln for ln in lines if ln.startswith("ssh ")) == 1


def test_old_worker_db_after_swap_is_rescued(fake):
    """An old-code worker recreates sespy/logs inside the NEW library right
    after the sespy rename: it is moved aside, never deleted."""
    db = b"REAL-FEEDBACK-" * 40
    fake.old_layout(db=db)
    prelude = ('mv() { command mv "$@" || return; '
               'if [ "$*" = "-T sespy.incoming sespy" ]; then '
               'mkdir -p sespy/logs && printf OLD-WORKER > sespy/logs/feedback.db; fi; }')
    _ok(fake.run(STUB_SSH_PRELUDE=prelude), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == db
    assert not (fake.app / "sespy" / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1
    assert (rescued[0] / "feedback.db").read_bytes() == b"OLD-WORKER"
    assert "WARNING" in fake.out and rescued[0].name in fake.out


def test_old_worker_db_in_old_package_is_rescued(fake):
    """An old worker recreates sespy/logs between the logs move and the sespy
    rename: it lands in sespy.old, which must not be deleted with it."""
    db = b"REAL-FEEDBACK-" * 40
    fake.old_layout(db=db)
    prelude = ('mv() { command mv "$@" || return; '
               'if [ "$*" = "-T sespy_app.incoming sespy_app" ]; then '
               'mkdir -p sespy/logs && printf OLD-WORKER-2 > sespy/logs/feedback.db; fi; }')
    _ok(fake.run(STUB_SSH_PRELUDE=prelude), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == db
    assert not (fake.app / "sespy.old").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1
    assert (rescued[0] / "feedback.db").read_bytes() == b"OLD-WORKER-2"


def test_repeat_deploy_keeps_app_db(fake):
    db = b"SQLite format 3\x00" + b"APP-ROWS" * 300
    wal = b"APP-WAL" * 20
    fake.new_layout(db=db, wal=wal)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == db
    assert (fake.app / "sespy_app" / "logs" / "feedback.db-wal").read_bytes() == wal
    assert not (fake.app / "sespy" / "logs").exists()
    assert _rescued(fake) == []


def test_check_live_runs_from_library_root(fake):
    fake.settings_on()
    _ok(fake.run(), fake)
    script = _native(fake.lib_posix + "/tests/parity/check_live.py")
    checks = fake.check_calls()
    assert len(checks) == 1 and checks[0].split()[1] == script
    assert all(c.split()[1] == script for c in fake.calls("check_live"))
    assert fake.calls("pythonpath") and all(
        ln == f"pythonpath {_native(fake.lib_posix)}" for ln in fake.calls("pythonpath"))
    assert not (fake.repo / "tests").exists(), "the app checkout carries no check_live.py"


# ---------------------------------------------------------------------------
# Settings parse parity: deploy.sh's bash mirror vs sespy.r_kb (Ruling F10)
# ---------------------------------------------------------------------------
PARSE_CASES = {
    "absent": None,
    "empty_file": "",
    "no_matching_line": "OTHER=1\nFOO=/x\n",
    "empty_value": "SESPY_R_DATA_DIR=\n",
    "off_lower": "SESPY_R_DATA_DIR=off\n",
    "off_upper": "SESPY_R_DATA_DIR=OFF\n",
    "off_title": "SESPY_R_DATA_DIR=Off\n",
    "off_padded": "SESPY_R_DATA_DIR=  off \t\n",
    "plain_path": "SESPY_R_DATA_DIR=/srv/data/x\n",
    "double_quoted": 'SESPY_R_DATA_DIR="/srv/data/x"\n',
    "single_quoted": "SESPY_R_DATA_DIR='/srv/data/x'\n",
    "quoted_off": 'SESPY_R_DATA_DIR="off"\n',
    "whitespace_around": "SESPY_R_DATA_DIR= \t/srv/data/x \t \n",
    "whitespace_only": "SESPY_R_DATA_DIR=   \n",
    "leading_space_line": "  SESPY_R_DATA_DIR=/srv/data/x\n",
    "export_prefix": "export SESPY_R_DATA_DIR=/srv/data/x\n",
    "spaces_around_equals": "SESPY_R_DATA_DIR = /srv/data/x\n",
    "lowercase_key": "sespy_r_data_dir=/srv/data/x\n",
    "comment_line": "# SESPY_R_DATA_DIR=off\n",
    "comment_then_value": "# SESPY_R_DATA_DIR=off\nSESPY_R_DATA_DIR=/srv/data/y\n",
    "trailing_comment": "SESPY_R_DATA_DIR=/srv/data/x # note\n",
    "duplicates_last_wins": "SESPY_R_DATA_DIR=/a\nOTHER=1\nSESPY_R_DATA_DIR=/b\n",
    "duplicates_last_empty": "SESPY_R_DATA_DIR=/a\nSESPY_R_DATA_DIR=\n",
    "duplicates_last_off_first_path": "SESPY_R_DATA_DIR=off\nSESPY_R_DATA_DIR=/c\n",
    "crlf_path": "SESPY_R_DATA_DIR=/srv/data/x\r\n",
    "crlf_off": "OTHER=1\r\nSESPY_R_DATA_DIR=off\r\n",
    "crlf_empty": "SESPY_R_DATA_DIR=\r\n",
    "lone_cr": "OTHER=1\rSESPY_R_DATA_DIR=/srv/data/z\r",
    "no_trailing_newline": "SESPY_R_DATA_DIR=/srv/data/x",
    "value_with_equals": "SESPY_R_DATA_DIR=/a=b\n",
    "bom_first_line": "\ufeffSESPY_R_DATA_DIR=/srv/data/x\n",
    "bom_off": "﻿SESPY_R_DATA_DIR=off\n",
    "bom_second_line_not_stripped": "OTHER=1\n﻿SESPY_R_DATA_DIR=off\n",
    "us_trailing_off": "SESPY_R_DATA_DIR=off\x1f\n",
    "us_around_path": "SESPY_R_DATA_DIR=\x1f /srv/data/x\x1f\t\n",
    "us_interior_kept": "SESPY_R_DATA_DIR=/srv/a\x1fb\n",
    "fs_gs_rs_split": "OTHER=1\x1cSESPY_R_DATA_DIR=/srv/fs\x1dX=1\x1eY=2\n",
    "bom_then_value":"\ufeffOTHER=1\nSESPY_R_DATA_DIR=/srv/data/x\n",
    "form_feed_split": "OTHER=1\fSESPY_R_DATA_DIR=/srv/data/ff\n",
    # bytes: not valid UTF-8 (final review F1); the app decodes with errors="replace"
    "non_utf8_comment": "# Šiauliai\n".encode("cp1257") + b"SESPY_R_DATA_DIR=/srv/data/x\n",
    "non_utf8_before_newline_off": b"OTHER=caf\xe9\nSESPY_R_DATA_DIR=off\n",
    "non_utf8_after_bom": b"\xef\xbb\xbf# \xff\xfe\r\nSESPY_R_DATA_DIR=/srv/data/x\r\n",
    "non_utf8_after_value_line": b"SESPY_R_DATA_DIR=/srv/data/x\n# \x81\x8d\x8f\n",
    # Known difference, not a case: bash `read` drops NUL bytes, so deploy.sh
    # reads "/srv/da\0ta" as /srv/data, while the app keeps the NUL, cannot
    # stat the path and uses the shipped copy (fails closed; test_r_kb_registry).
}


def _app_text(v: str | bytes | None) -> str | None:
    """What Registry._read_settings hands the parser for file contents `v`."""
    if v is None:
        return None
    raw = v if isinstance(v, bytes) else v.encode("utf-8")
    return raw.decode("utf-8-sig", errors="replace")

PARSE_SCRIPT = """
source "$1"
if [ "$2" = absent ]; then
  resolve_override_dir absent
else
  resolve_override_dir present < "$3"
fi
printf '|rc=%s' "$?"
"""


@pytest.fixture(scope="module")
def deploy_copy(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("deploy_parse").resolve()
    _copy_lf(ROOT / "deploy" / "deploy.sh", d / "deploy.sh")
    (d / "parse.sh").write_bytes(PARSE_SCRIPT.encode())
    return d


@pytest.mark.parametrize("case", list(PARSE_CASES))
def test_settings_parse_matches_python(deploy_copy, case):
    text = PARSE_CASES[case]
    data = deploy_copy / f"{case}.env"
    if text is not None:  # bytes: no newline translation
        data.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    cp = subprocess.run(
        [BASH, _posix(deploy_copy / "parse.sh"), _posix(deploy_copy / "deploy.sh"),
         "absent" if text is None else "present", _posix(data)],
        capture_output=True)
    out = cp.stdout.decode("utf-8")
    assert out.endswith("|rc=0"), (out, cp.stderr)
    bash_value = out[: -len("|rc=0")]
    # the app reads the file as utf-8-sig (Registry._read_settings): a BOM is dropped
    py = r_kb.override_dir_from({}, _app_text(text), LAGUNA_R_DATA_DIR)
    assert bash_value == ("" if py is None else py), case


def test_parse_cases_cover_both_outcomes():
    results = {r_kb.override_dir_from({}, _app_text(t), LAGUNA_R_DATA_DIR)
               for t in PARSE_CASES.values()}
    assert None in results and LAGUNA_R_DATA_DIR in results
    assert "/srv/data/x" in results


SAFE_CASES = ["/srv/shiny-server/marinesabres/data", "/a_b/c.d/e@f+g-h", "/", "//", "/srv/a b",
              "relative", "'/q'", "/srv/dätä", "/srv/~x", "/srv/$(id)", "/srv/a;b", "", "/srv/a\tb"]


def test_safe_dir_rule_matches_check_live(deploy_copy):
    check_live = _check_live()
    # Values go through a file: MSYS re-parses argv quotes and would strip '...'.
    cases = deploy_copy / "safe_cases.txt"
    cases.write_bytes("".join(v + "\n" for v in SAFE_CASES).encode("utf-8"))
    script = ('source "$1"; while IFS= read -r v; do '
              'if is_safe_remote_dir "$v"; then echo 1; else echo 0; fi; done < "$2"')
    cp = subprocess.run([BASH, "-c", script, "_", _posix(deploy_copy / "deploy.sh"), _posix(cases)],
                        capture_output=True)
    got = cp.stdout.decode().split()
    want = ["1" if check_live.SAFE_REMOTE.match(v) else "0" for v in SAFE_CASES]
    assert got == want, list(zip(SAFE_CASES, got, want))


def test_deploy_default_matches_app_constant():
    text = (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8")
    m = re.search(r'^DEFAULT_R_DATA_DIR="([^"]*)"', text, re.M)
    assert m, "DEFAULT_R_DATA_DIR not found in deploy.sh"
    assert m.group(1) == LAGUNA_R_DATA_DIR


@pytest.mark.parametrize("content", [b"STRAY-OLD-WORKER-ROW" * 20, None], ids=["db", "empty_dir"])
def test_stray_sespy_logs_in_new_layout_is_rescued(fake, content):
    """After the cutover an old-code worker that outlived it recreates
    sespy/logs inside the library (even just by opening the Feedback modal):
    in the new layout that is moved aside, never a two-stores abort."""
    db = b"SQLite format 3\x00" + b"APP-ROWS" * 100
    fake.new_layout(db=db)
    if content is None:
        (fake.app / "sespy" / "logs").mkdir(parents=True)
    else:
        fake.put("sespy/logs/feedback.db", content)
    _ok(fake.run(), fake)
    assert "two feedback stores" not in fake.out
    assert "was recreated by a pre-cutover worker" in fake.out
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == db
    assert not (fake.app / "sespy" / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1
    if content is None:
        assert list(rescued[0].iterdir()) == []
    else:
        assert (rescued[0] / "feedback.db").read_bytes() == content
    assert (fake.app / "restart.txt").is_file(), "the deploy continued"


# plan 4 pre-cutover hardening (plan-3 final review M1 and the T6 items)
# ---------------------------------------------------------------------------
def test_half_cutover_rerun_completes(fake):
    """M1: the cutover chain died right after the sespy_app pair. The new
    sespy_app/ holds the migrated store, the monolith sespy/ and the old
    app.py stay live, and a Feedback open recreated sespy/logs. The rerun
    moves that newer store aside (never a two-stores abort) and finishes."""
    migrated = {"feedback.db": b"SQLite format 3\x00" + b"MIGRATED-ROWS" * 200,
                "feedback.db-wal": b"MIGRATED-WAL" * 30,
                "feedback.db-shm": b"MIGRATED-SHM" * 10}
    fresh = {"feedback.db": b"SQLite format 3\x00" + b"FRESH-MONOLITH" * 5,
             "feedback.db-wal": b"FRESH-WAL" * 7,
             "feedback.db-shm": b"FRESH-SHM" * 3}
    fake.old_layout()
    fake.put("app.py", "print('old app')\n")
    fake.put("sespy_app/__init__.py", '__version__ = "1.0.0"\n')
    fake.put("sespy_app/views.py", "new app code")
    for name, data in migrated.items():
        fake.put(f"sespy_app/logs/{name}", data)
    for name, data in fresh.items():
        fake.put(f"sespy/logs/{name}", data)
    # what the dying run had already uploaded
    fake.put("sespy.incoming/__init__.py", "uploaded library")
    fake.put("app.py.incoming", "print('uploaded app')\n")
    _ok(fake.run(), fake)
    assert "two feedback stores" not in fake.out
    assert not (fake.app / "sespy" / "modules").exists()
    assert (fake.app / "sespy" / "__init__.py").read_text() == (fake.lib / "sespy" / "__init__.py").read_text()
    assert not (fake.app / "sespy" / "logs").exists()
    for name, data in migrated.items():
        assert (fake.app / "sespy_app" / "logs" / name).read_bytes() == data, name
    rescued = _rescued(fake)
    assert len(rescued) == 1
    for name, data in fresh.items():
        assert (rescued[0] / name).read_bytes() == data, name
    assert "WARNING" in fake.out and rescued[0].name in fake.out
    assert (fake.app / "app.py").read_text() == "print('app')\n"
    assert (fake.app / "restart.txt").is_file()


def test_library_staged_from_tag_only(fake):
    """T6: the library is staged with git archive of the pinned tag, so an
    ignored file under the checkout's sespy/ (invisible to git status
    --porcelain) never ships."""
    lib = fake.lib
    gitignore = lib / ".gitignore"
    _write_lf(gitignore, gitignore.read_text(encoding="utf-8") + "scratch.db\n")
    _git(lib, "add", ".gitignore")
    _git(lib, "commit", "-q", "-m", "ignore scratch.db")
    _git(lib, "tag", "-f", f"v{PIN}")
    _write_lf(lib / "sespy" / "scratch.db", "SCRATCH")
    _write_lf(lib / "sespy" / "__pycache__" / "x.cpython-312.pyc", "BYTECODE")
    assert _git(lib, "status", "--porcelain") == ""
    prelude = ('mv() { if [ "$*" = "-T sespy.incoming sespy" ]; then '
               'cp -r sespy.incoming "$STUB_DIR/seen_incoming"; fi; command mv "$@"; }')
    _ok(fake.run(STUB_SSH_PRELUDE=prelude), fake)
    seen = fake.stubs / "seen_incoming"
    assert seen.is_dir(), "the uploaded sespy.incoming was not captured"
    assert not (seen / "scratch.db").exists()
    got = sorted("sespy/" + p.relative_to(seen).as_posix() for p in seen.rglob("*") if p.is_file())
    want = sorted(ln for ln in _git(lib, "ls-tree", "-r", "--name-only", f"v{PIN}", "sespy").splitlines() if ln)
    assert want and got == want
    assert not any("/logs/" in p or "__pycache__" in p for p in got)


def test_old_restored_when_stray_dir_has_no_init(fake):
    """T6: a swap died between the sespy pair's renames and an old worker then
    recreated a bare sespy/ holding only logs/. The prologue sets those logs
    aside, removes the empty dir and restores sespy.old, deleting no store."""
    app_db = b"SQLite format 3\x00" + b"APP-ROWS" * 120
    stray_db = b"STRAY-WORKER-ROW" * 20
    fake.put("sespy_app/__init__.py", '__version__ = "1.0.0"\n')
    fake.put("sespy_app/logs/feedback.db", app_db)
    fake.put("sespy.old/__init__.py", '__version__ = "1.17.9"\n')
    fake.put("sespy.old/core.py", "old library")
    fake.put("sespy/logs/feedback.db", stray_db)
    prelude = ('mv() { command mv "$@" || return; '
               'if [ "$*" = "-T sespy.old sespy" ]; then : > "$STUB_DIR/restored"; fi; }')
    _ok(fake.run(STUB_SSH_PRELUDE=prelude), fake)
    assert (fake.stubs / "restored").exists(), "sespy.old was not restored over the stray dir"
    rescued = _rescued(fake)
    assert len(rescued) == 1
    assert (rescued[0] / "feedback.db").read_bytes() == stray_db
    assert (fake.app / "sespy" / "__init__.py").is_file()
    assert not (fake.app / "sespy.old").exists()
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == app_db
    everything = {p.read_bytes() for p in fake.app.rglob("*") if p.is_file()}
    assert {app_db, stray_db} <= everything, "a feedback store was deleted"


# ---------------------------------------------------------------------------
# deploy/rollback_to_monolith.sh (plan 4 Task 2): roll production back from the
# split layout to the SESPy v1.17.x monolith. The monolith checkout is a fake
# git repo tagged v1.17.1 whose deploy/deploy.sh is a stub: it logs its env and
# args, and (unless told otherwise) applies the monolith layout to the fake
# server the way a real v1.17.1 redeploy plus a first monolith request would:
# sespy/ becomes the monolith (modules/) with a fresh sespy/logs/feedback.db.
# It never touches restart.txt, so those assertions are about the chain.

STUB_MONO_DEPLOY = """#!/usr/bin/env bash
printf 'mono server=%s dir=%s repo=%s mosaic=%s args=%s\\n' \\
  "${DEPLOY_SERVER:-}" "${DEPLOY_DIR:-}" "${DEPLOY_REPO_ROOT:-}" "${DEPLOY_MOSAIC_DIR:-}" "$*" >> "$STUB_LOG"
[ "${STUB_MONO_EXIT:-0}" = 0 ] || exit "$STUB_MONO_EXIT"
if [ "${STUB_MONO_APPLY:-1}" = 1 ]; then
  cd "$DEPLOY_DIR" || exit 9
  rm -rf sespy && mkdir -p sespy/modules || exit 9
  printf '__version__ = "1.17.1"\\n' > sespy/__init__.py
  : > sespy/modules/__init__.py
  if [ "${STUB_MONO_FRESH:-1}" = 1 ]; then
    mkdir -p sespy/logs && printf 'FRESH-MONOLITH-DB' > sespy/logs/feedback.db
  fi
  printf 'print("monolith app")\\n' > app.py
fi
exit 0
"""

ROLLBACK = "rollback_to_monolith.sh"
LIVE_DB = b"SQLite format 3\x00" + b"LIVE-STORE-ROW" * 150
LIVE_WAL = b"LIVE-WAL" * 40
LIVE_SHM = b"LIVE-SHM" * 20
CHAIN_RETIRE = "mv -T sespy_app sespy_app.retired"
CHAIN_MV = "mv -T sespy_app.retired/logs sespy/logs"
STRAY_DB = b"STRAY-WORKER-ROW" * 25


def _build_mono(path: Path, *, tag: str = "v1.17.1", modules: bool = True) -> Path:
    _write_lf(path / "sespy" / "__init__.py", '__version__ = "1.17.1"\n')
    if modules:
        _write_lf(path / "sespy" / "modules" / "__init__.py", "")
    _write_lf(path / "deploy" / "deploy.sh", STUB_MONO_DEPLOY)
    _write_lf(path / ".gitignore", "deploy/config.env\n")
    _git(path, "init", "-q")
    _git(path, "config", "core.autocrlf", "false")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "monolith")
    _git(path, "tag", tag)
    return path


def _with_rollback(fake: Fake) -> Fake:
    _copy_lf(ROOT / "deploy" / ROLLBACK, fake.repo / "deploy" / ROLLBACK)
    return fake


def _mosaic(fake: Fake) -> Path:
    m = fake.server / "mosaic"
    m.mkdir(parents=True, exist_ok=True)
    return m


def _split_with_live_store(fake: Fake) -> None:
    fake.new_layout(db=LIVE_DB, wal=LIVE_WAL)
    fake.put("sespy_app/logs/feedback.db-shm", LIVE_SHM)
    fake.put("app.py", "from sespy_app.app import app\n")


def _server_snapshot(fake: Fake) -> dict[str, bytes]:
    return {p.relative_to(fake.server).as_posix(): p.read_bytes()
            for p in fake.server.rglob("*") if p.is_file()}


def _rollback(fake: Fake, mono: Path | str | None, *args: str, **kw) -> subprocess.CompletedProcess:
    env = {}
    if mono is not None:
        env["MONOLITH_ROOT"] = mono if isinstance(mono, str) else _posix(mono)
    return fake.run(*args, _script=ROLLBACK, **env, **kw)


def test_rollback_bash_syntax():
    cp = subprocess.run([BASH, "-n", _posix(ROOT / "deploy" / ROLLBACK)], capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr


def test_rollback_chain_restores_monolith_layout(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    mosaic = _mosaic(fake)
    _split_with_live_store(fake)
    cp = _rollback(fake, mono, "--run", DEPLOY_MOSAIC_DIR=_posix(mosaic))
    _ok(cp, fake)
    monos = fake.calls("mono")
    assert monos == [f"mono server={SERVER} dir={fake.app_posix} repo={_posix(mono)} "
                     "mosaic= args=--rollback"], fake.log_lines()
    # the live store (with its sidecars) is the monolith's store again
    logs = fake.app / "sespy" / "logs"
    assert (logs / "feedback.db").read_bytes() == LIVE_DB
    assert (logs / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert (logs / "feedback.db-shm").read_bytes() == LIVE_SHM
    # the monolith's fresh DB is set aside, not deleted
    rescued = _rescued(fake)
    assert len(rescued) == 1, rescued
    assert (rescued[0] / "feedback.db").read_bytes() == b"FRESH-MONOLITH-DB"
    assert not (fake.app / "sespy_app").exists()
    assert (fake.app / "sespy" / "modules" / "__init__.py").is_file()
    assert (fake.app / "restart.txt").is_file()
    assert (mosaic / "restart.txt").is_file()
    chain = fake.calls("ssh")
    assert len(chain) == 1 and CHAIN_MV in chain[0], chain
    # rename first: sespy_app is retired before the store is read
    assert chain[0].index(CHAIN_RETIRE) < chain[0].index(CHAIN_MV)
    # the live sespy_app path is never rm -rf'd, only the retired dir
    assert not re.search(r"rm -rf sespy_app(?!\.retired)", chain[0]), chain[0]
    assert f"touch '{fake.app_posix}/restart.txt'" in chain[0]
    # M4: step 1 saw an empty DEPLOY_MOSAIC_DIR (asserted above); only the
    # chain restarts MosaicSES, after sespy_app/ is gone
    assert f"touch '{_posix(mosaic)}/restart.txt'" in chain[0]
    assert chain[0].index("rmdir sespy_app") < chain[0].index(f"touch '{_posix(mosaic)}/restart.txt'")


def test_rollback_chain_right_after_monolith_deploy(fake):
    """The state Step 0 proved the real v1.17.1 script leaves: the monolith
    sespy/ with NO sespy/logs yet, the live store still in sespy_app/logs.
    The store moves back whole and nothing is set aside."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_FRESH="0"), fake)
    logs = fake.app / "sespy" / "logs"
    assert (logs / "feedback.db").read_bytes() == LIVE_DB
    assert (logs / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert (logs / "feedback.db-shm").read_bytes() == LIVE_SHM
    assert _rescued(fake) == []
    assert not (fake.app / "sespy_app").exists()
    assert (fake.app / "restart.txt").is_file()


def test_rollback_chain_refuses_without_monolith(fake):
    """The monolith deploy 'succeeded' but sespy/modules is absent (the v1.17.1
    redeploy did not happen): the chain stops before touching anything."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    mosaic = _mosaic(fake)
    _split_with_live_store(fake)
    before = _server_snapshot(fake)
    cp = _rollback(fake, mono, "--run", DEPLOY_MOSAIC_DIR=_posix(mosaic), STUB_MONO_APPLY="0")
    assert cp.returncode != 0, fake.out
    assert len(fake.calls("mono")) == 1
    chain = fake.calls("ssh")
    assert len(chain) == 1 and "[ -d sespy/modules ]" in chain[0], chain
    assert "sespy/modules" in fake.out
    assert _server_snapshot(fake) == before
    assert not (fake.app / "restart.txt").exists() and not (mosaic / "restart.txt").exists()


def test_rollback_stops_when_monolith_deploy_fails(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    before = _server_snapshot(fake)
    cp = _rollback(fake, mono, "--run", STUB_MONO_EXIT="1")
    assert cp.returncode != 0, fake.out
    monos = fake.calls("mono")
    assert len(monos) == 1 and monos[0].endswith("args=--rollback"), monos
    assert fake.calls("ssh") == [] and fake.calls("scp") == []
    assert _server_snapshot(fake) == before
    assert "monolith" in fake.out.lower() and "chain" in fake.out.lower(), fake.out


def _bad_root(fake: Fake, case: str) -> tuple[str | None, str]:
    """A MONOLITH_ROOT that is wrong in exactly one way; returns (value, reason)."""
    if case == "unset":
        _build_mono(fake.base / "mono")
        return None, "not set"
    if case == "relative":
        mono = _build_mono(fake.base / "mono")
        rel = os.path.relpath(mono, os.getcwd()).replace("\\", "/")
        assert not rel.startswith("/") and (Path(os.getcwd()) / rel / "sespy" / "modules").is_dir()
        return rel, "not an absolute path"
    if case == "no_modules":
        return _posix(_build_mono(fake.base / "mono", modules=False)), "sespy/modules"
    if case == "off_tag":
        mono = _build_mono(fake.base / "mono")
        _write_lf(mono / "later.txt", "after the tag\n")
        _git(mono, "add", "later.txt")
        _git(mono, "commit", "-q", "-m", "after the tag")
        assert _git(mono, "status", "--porcelain") == ""
        return _posix(mono), "v1.17."
    if case == "dirty":
        mono = _build_mono(fake.base / "mono")
        _write_lf(mono / "untracked.txt", "dirt\n")
        return _posix(mono), "not clean"
    raise AssertionError(case)


@pytest.mark.parametrize("case", ["unset", "relative", "no_modules", "off_tag", "dirty"])
def test_rollback_rejects_bad_monolith_root(fake, case):
    _with_rollback(fake)
    _split_with_live_store(fake)
    before = _server_snapshot(fake)
    value, reason = _bad_root(fake, case)
    cp = _rollback(fake, value, "--run")
    assert cp.returncode != 0, fake.out
    assert "MONOLITH_ROOT" in fake.out and reason in fake.out, fake.out
    assert fake.calls("mono") == [] and fake.calls("ssh") == [] and fake.calls("scp") == []
    assert _server_snapshot(fake) == before


def test_rollback_aborts_without_server_config(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    assert not (fake.repo / "deploy" / "config.env").exists()
    cp = _rollback(fake, mono, "--run", _drop=("DEPLOY_SERVER", "DEPLOY_DIR"))
    assert cp.returncode != 0, fake.out
    assert "DEPLOY_SERVER" in fake.out and "DEPLOY_DIR" in fake.out, fake.out
    assert fake.calls("mono") == [] and fake.calls("ssh") == []


def test_rollback_exports_app_config_env(fake):
    """The app's deploy/config.env is sourced and its server values exported:
    a fresh v1.17.1 worktree has no config.env of its own."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    mosaic = _mosaic(fake)
    _write_lf(fake.repo / "deploy" / "config.env",
              f"DEPLOY_SERVER={SERVER}\nDEPLOY_DIR={fake.app_posix}\nDEPLOY_MOSAIC_DIR={_posix(mosaic)}\n")
    _split_with_live_store(fake)
    cp = _rollback(fake, mono, "--run", _drop=("DEPLOY_SERVER", "DEPLOY_DIR", "DEPLOY_MOSAIC_DIR"))
    _ok(cp, fake)
    assert fake.calls("mono") == [f"mono server={SERVER} dir={fake.app_posix} repo={_posix(mono)} "
                                  "mosaic= args=--rollback"], fake.log_lines()
    assert (mosaic / "restart.txt").is_file()
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB


def test_rollback_without_run_only_prints(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    before = _server_snapshot(fake)
    cp = _rollback(fake, mono)
    _ok(cp, fake)
    assert "deploy.sh --rollback" in fake.out and CHAIN_MV in fake.out, fake.out
    assert "--run" in fake.out
    assert fake.log_lines() == []
    assert _server_snapshot(fake) == before


def test_rollback_chain_rerun_keeps_live_store(fake):
    """A rerun after the chain died between moving the logs and removing
    sespy_app/ (or with no app store at all) keeps sespy/logs as the store and
    finishes; a second rerun is a no-op that still exits 0."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy/logs/feedback.db", LIVE_DB)
    fake.put("sespy_app/__init__.py", '__version__ = "1.0.0"\n')
    for _ in range(2):
        _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
        assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
        assert _rescued(fake) == []
        assert not (fake.app / "sespy_app").exists()


# --- fix round 1: rename-first chain, strays, guard, config warning ---------
def _monolith_with_live_store(fake: Fake) -> None:
    """A completed rollback: the monolith sespy/ owns the live sespy/logs."""
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy/logs/feedback.db", LIVE_DB)


def test_rollback_rerun_after_completion_sets_bare_stray_aside(fake):
    """I1 scenario A: after a completed rollback a pre-rollback split session
    recreated a bare sespy_app/logs (no __init__.py). A rerun keeps the live
    monolith sespy/logs and sets the stray aside; sespy_app/ is gone."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _monolith_with_live_store(fake)
    fake.put("sespy_app/logs/feedback.db", STRAY_DB)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB, rescued
    assert not (fake.app / "sespy_app").exists()
    assert not (fake.app / "sespy_app.retired").exists()


def test_rollback_rerun_resumes_retired_store(fake):
    """A death right after the retire rename leaves the live store in
    sespy_app.retired/logs; meanwhile the monolith wrote sespy/logs and a stray
    worker recreated a bare sespy_app/logs. The rerun resumes: the retired
    store becomes sespy/logs, both others are set aside, nothing is deleted."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy/logs/feedback.db", "FRESH-MONOLITH-DB")
    fake.put("sespy_app.retired/__init__.py", '__version__ = "1.0.0"\n')
    fake.put("sespy_app.retired/logs/feedback.db", LIVE_DB)
    fake.put("sespy_app.retired/logs/feedback.db-wal", LIVE_WAL)
    fake.put("sespy_app/logs/feedback.db", STRAY_DB)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    logs = fake.app / "sespy" / "logs"
    assert (logs / "feedback.db").read_bytes() == LIVE_DB
    assert (logs / "feedback.db-wal").read_bytes() == LIVE_WAL
    rescued = sorted((r / "feedback.db").read_bytes() for r in _rescued(fake))
    assert rescued == sorted([b"FRESH-MONOLITH-DB", STRAY_DB]), rescued
    assert not (fake.app / "sespy_app.retired").exists()
    assert not (fake.app / "sespy_app").exists()


def test_rollback_stray_recreated_during_chain_is_set_aside(fake):
    """M2 / I2: a split worker recreates sespy_app/logs right after the retire
    rename. It is set aside (never rm -rf'd); the live store still moves back."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    prelude = ('mv() { command mv "$@" || return; '
               'if [ "$*" = "-T sespy_app sespy_app.retired" ]; then '
               'mkdir -p sespy_app/logs && printf STRAY-RACE > sespy_app/logs/feedback.db; fi; }')
    _ok(_rollback(fake, mono, "--run", STUB_MONO_FRESH="0", STUB_SSH_PRELUDE=prelude), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"STRAY-RACE", rescued
    assert not (fake.app / "sespy_app").exists()
    assert not (fake.app / "sespy_app.retired").exists()


def test_rollback_stray_holding_more_than_logs_is_never_rm_rf(fake):
    """A recreated sespy_app/ holding anything besides logs/ stops the chain at
    rmdir: its logs are set aside first, the rest is left for a human."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _monolith_with_live_store(fake)
    fake.put("sespy_app/logs/feedback.db", STRAY_DB)
    fake.put("sespy_app/unexpected.txt", "keep me")
    cp = _rollback(fake, mono, "--run", STUB_MONO_APPLY="0")
    assert cp.returncode != 0, fake.out
    assert "more than logs/" in fake.out, fake.out
    assert (fake.app / "sespy_app" / "unexpected.txt").read_text() == "keep me"
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB
    assert not (fake.app / "restart.txt").exists()


def test_rollback_installed_and_retired_together_stops(fake):
    """Both an installed sespy_app/ and sespy_app.retired/: which one holds the
    live store needs a human; the chain changes nothing."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy_app/__init__.py", '__version__ = "1.0.0"\n')
    fake.put("sespy_app/logs/feedback.db", LIVE_DB)
    fake.put("sespy_app.retired/logs/feedback.db", STRAY_DB)
    before = _server_snapshot(fake)
    cp = _rollback(fake, mono, "--run", STUB_MONO_APPLY="0")
    assert cp.returncode != 0, fake.out
    assert "sespy_app.retired" in fake.out, fake.out
    assert _server_snapshot(fake) == before


@pytest.mark.parametrize("var, value", [
    ("DEPLOY_DIR", "relative/dir"),
    ("DEPLOY_DIR", "/srv/a b"),
    ("DEPLOY_DIR", "/srv/x'y"),
    ("DEPLOY_DIR", "/srv/$(id)"),
    ("DEPLOY_DIR", ""),
    ("DEPLOY_DIR", "/srv/shiny-server/../SESPy"),
    ("DEPLOY_DIR", "/srv/./SESPy"),
    ("DEPLOY_DIR", "/srv/shiny-server/.."),
    ("DEPLOY_MOSAIC_DIR", "/srv/mosaic dir"),
    ("DEPLOY_MOSAIC_DIR", "/srv/shiny-server/../MosaicSES"),
])
def test_rollback_rejects_unsafe_server_paths(fake, var, value):
    """M1: the paths are single-quoted into a remote command that runs rm -rf,
    and cd must land exactly there: odd characters and . / .. segments are
    refused before any remote call. (An empty value goes in via a prelude: a
    Windows env block may not carry it.)"""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    before = _server_snapshot(fake)
    if value == "":
        cp = _rollback(fake, mono, "--run", _prelude=f"export {var}=")
    else:
        cp = _rollback(fake, mono, "--run", **{var: value})
    assert cp.returncode != 0, fake.out
    assert var in fake.out, fake.out
    assert fake.calls("mono") == [] and fake.calls("ssh") == [] and fake.calls("scp") == []
    assert _server_snapshot(fake) == before


@pytest.mark.parametrize("app_dir, mosaic_dir", [
    ("/srv/shiny-server/SESPy", "/srv/shiny-server/MosaicSES"),
    ("/srv/shiny-server/SESPy..v1_x-2", ""),
])
def test_rollback_accepts_normal_server_paths(fake, app_dir, mosaic_dir):
    """M1 positive: ordinary paths (and '..' inside a name, which is not a
    segment) pass the guard; print-only mode shows them and calls nothing."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    cp = _rollback(fake, mono, DEPLOY_DIR=app_dir, DEPLOY_MOSAIC_DIR=mosaic_dir) if mosaic_dir \
        else _rollback(fake, mono, DEPLOY_DIR=app_dir)
    _ok(cp, fake)
    assert f"cd '{app_dir}'" in fake.out, fake.out
    if mosaic_dir:
        assert f"touch '{mosaic_dir}/restart.txt'" in fake.out
    assert fake.log_lines() == []


@pytest.mark.parametrize("mode", ["print", "run"])
def test_rollback_warns_when_monolith_tree_has_config_env(fake, mode):
    """M3: a config.env in the monolith tree overrides the exported values
    inside the v1.17.x script; it is checked for existence only and warned
    about in both modes."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _write_lf(mono / "deploy" / "config.env", "")
    assert _git(mono, "status", "--porcelain") == ""
    _split_with_live_store(fake)
    cp = _rollback(fake, mono, *(["--run"] if mode == "run" else []))
    _ok(cp, fake)
    assert "WARNING" in fake.out and f"{_posix(mono)}/deploy/config.env exists" in fake.out, fake.out
    assert "same server and dir" in fake.out


def test_rollback_without_config_env_in_monolith_tree_does_not_warn(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    _ok(_rollback(fake, mono), fake)
    assert "config.env exists" not in fake.out


def test_deploy_refuses_interrupted_monolith_rollback(fake):
    """A rollback chain that died after retiring sespy_app/ leaves the live
    store in sespy_app.retired/logs. A deploy then must not start an empty
    store: it aborts before any upload or rename, changing nothing."""
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/legacy_view.py", "monolith UI")
    fake.put("sespy_app.retired/__init__.py", '__version__ = "1.0.0"\n')
    fake.put("sespy_app.retired/logs/feedback.db", LIVE_DB)
    before = _server_snapshot(fake)
    cp = fake.run()
    assert cp.returncode != 0, fake.out
    assert "rollback_to_monolith.sh --run" in fake.out and "interrupted" in fake.out, fake.out
    # no upload at all (the live pre-flight may have fetched reference data)
    assert fake.incoming_scps() == []
    assert [c for c in fake.calls("scp") if c.split()[-1].startswith(f"{SERVER}:")] == []
    assert not any(SWAP_APP in c or SWAP_LIB in c for c in fake.calls("ssh"))
    assert _server_snapshot(fake) == before


# --- branch fix wave: exit 7 and the MosaicSES restart warning --------------
@pytest.mark.parametrize("leftover", ["sespy_app.old", "sespy_app.incoming"])
def test_rollback_refuses_interrupted_app_deploy_leftovers(fake, leftover):
    """M1: an interrupted sespy-app deploy left the store in
    sespy_app.old/logs or sespy_app.incoming/logs (beside a bare stray
    sespy_app/). After the monolith redeploy the chain refuses with exit 7
    and changes nothing, instead of finishing with the history invisible."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy_app.old/__init__.py", '__version__ = "1.0.0"\n')
    fake.put(f"{leftover}/logs/feedback.db", LIVE_DB)
    fake.put("sespy_app/logs/feedback.db", STRAY_DB)
    before = _server_snapshot(fake)
    cp = _rollback(fake, mono, "--run", STUB_MONO_APPLY="0")
    assert cp.returncode == 7, fake.out
    assert f"{leftover}/logs holds a feedback store" in fake.out, fake.out
    assert "The monolith redeploy already ran; the layout chain changed nothing" in fake.out, fake.out
    assert "ROLLBACK.md" in fake.out and "deploy/deploy.sh once" not in fake.out
    assert _server_snapshot(fake) == before
    assert len(fake.calls("ssh")) == 1


# The exit-7 manual fix, exactly as deploy/ROLLBACK.md gives it.
EXIT7_FIX = {
    d: f"[ -d {d}/logs ] && mkdir sespy_app.retired && "
       f"{{ mv -T {d}/logs sespy_app.retired/logs || rmdir sespy_app.retired; }}"
    for d in ("sespy_app.incoming", "sespy_app.old")
}


def test_rollback_md_gives_the_tested_exit7_commands():
    text = (ROOT / "deploy" / "ROLLBACK.md").read_text(encoding="utf-8")
    for cmd in EXIT7_FIX.values():
        assert f"`{cmd}`" in text, cmd


def _remote(fake: Fake, cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run([BASH, "-c", f"cd '{fake.app_posix}' && {cmd}"], capture_output=True, text=True)


def test_rollback_exit7_cutover_day_recovery(fake):
    """The cutover-day state: deploy.sh moved sespy/logs into
    sespy_app.incoming/logs and died before renaming .incoming; a rollback then
    redeploys the monolith and stops at exit 7. Pasting the WRONG (.old)
    variant changes nothing and leaves no empty sespy_app.retired; the .incoming
    variant plus a rerun moves the store back, leaving only the emptied
    .incoming (which the next deploy.sh prologue removes)."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy_app.incoming/__init__.py", '__version__ = "1.0.1"\n')
    fake.put("sespy_app.incoming/logs/feedback.db", LIVE_DB)
    fake.put("sespy_app.incoming/logs/feedback.db-wal", LIVE_WAL)
    assert _rollback(fake, mono, "--run", STUB_MONO_APPLY="0").returncode == 7, fake.out
    before = _server_snapshot(fake)
    assert _remote(fake, EXIT7_FIX["sespy_app.old"]).returncode != 0
    assert not (fake.app / "sespy_app.retired").exists()
    assert _server_snapshot(fake) == before
    assert _remote(fake, EXIT7_FIX["sespy_app.incoming"]).returncode == 0
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    logs = fake.app / "sespy" / "logs"
    assert (logs / "feedback.db").read_bytes() == LIVE_DB
    assert (logs / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert _rescued(fake) == []
    assert not (fake.app / "sespy_app.retired").exists()
    assert not (fake.app / "sespy_app").exists()
    assert not (fake.app / "sespy_app.incoming" / "logs").exists()


@pytest.mark.parametrize("leftover", ["sespy_app.incoming", "sespy_app.old"])
def test_deploy_prologue_clears_emptied_exit7_leftovers(fake, leftover):
    """m3: after the manual exit-7 fix and a finished rollback, the emptied
    .incoming/ or .old/ stays. The next deploy cleans it up (.incoming is
    removed; .old is restored, then replaced by the swap) and the cutover
    migrates the monolith's sespy/logs as usual."""
    fake.old_layout(db=LIVE_DB)
    fake.put(f"{leftover}/__init__.py", '__version__ = "1.0.1"\n')
    _ok(fake.run(), fake)
    for d in ("sespy_app.incoming", "sespy_app.old"):
        assert not (fake.app / d).exists(), d
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert _rescued(fake) == []


def test_rollback_exit7_check_adds_no_remote_call_in_print_mode(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    _ok(_rollback(fake, mono), fake)
    assert "sespy_app.incoming" in fake.out and "exit 7" in fake.out
    assert fake.log_lines() == []


@pytest.mark.parametrize("mode", ["print", "run"])
def test_rollback_warns_when_mosaic_dir_empty(fake, mode):
    """M2: with no DEPLOY_MOSAIC_DIR, MosaicSES is not restarted; say so."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    _ok(_rollback(fake, mono, *(["--run"] if mode == "run" else [])), fake)
    assert "MosaicSES will NOT be restarted" in fake.out, fake.out


def test_rollback_no_mosaic_warning_when_mosaic_dir_set(fake):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    mosaic = _mosaic(fake)
    _split_with_live_store(fake)
    _ok(_rollback(fake, mono, DEPLOY_MOSAIC_DIR=_posix(mosaic)), fake)
    assert "MosaicSES will NOT be restarted" not in fake.out


def test_monolith_tree_abort_points_to_rollback(fake):
    """M3: deploying a tree without sespy_app/ (a pre-split monolith tag)
    aborts before any remote call and names the monolith rollback."""
    shutil.rmtree(fake.repo / "sespy_app")
    cp = fake.run("--rollback")
    assert cp.returncode != 0, fake.out
    assert "rollback_to_monolith.sh" in fake.out and "ROLLBACK.md section B" in fake.out, fake.out
    assert fake.calls("ssh") == [] and fake.calls("scp") == []


# ---------------------------------------------------------------------------
# Feedback store home $APP_DIR/logs (razinkele/SESPy#36). The installed and
# the staged sespy_app/feedback_store.py are copies of THIS repo's module (the
# marker literal cannot drift); "unmarked" code is a pre-#36 stand-in. Every
# remote mv is traced to $STUB_DIR/mv.log, so "no store move" and "moved once,
# before the renames" are about what ran, not about the command text.
# ---------------------------------------------------------------------------
STORE_SRC = ROOT / "sespy_app" / "feedback_store.py"
STORE_MARKER = "# feedback-store-home: app-dir"
UNMARKED_STORE = '"""pre-#36 feedback store: sespy_app/logs/feedback.db only"""\n'
MV_TRACE = 'printf "%s\\n" "$*" >> "$STUB_DIR/mv.log"'
MV_TRACED = "mv() { " + MV_TRACE + '; command mv "$@"; }'
APP_STORE = {"feedback.db": b"SQLite format 3\x00" + b"APP-HOME-ROW" * 150,
             "feedback.db-wal": b"APP-HOME-WAL" * 30,
             "feedback.db-shm": b"APP-HOME-SHM" * 10}


def _stage_store(fake: Fake, marked: bool = True) -> None:
    dst = fake.repo / "sespy_app" / "feedback_store.py"
    if marked:
        _copy_lf(STORE_SRC, dst)
    else:
        _write_lf(dst, UNMARKED_STORE)


def _age(path: Path, minutes: int = 2 * 1440) -> None:
    """Backdate PATH's mtime (scp stamps the deploy time on the server)."""
    t = time.time() - minutes * 60
    os.utime(path, (t, t))


def _install_store(fake: Fake, marked: bool = True, aged: bool = True) -> None:
    """Installed store module; by default live for two days, past the
    24 h migration wait."""
    dst = fake.app / "sespy_app" / "feedback_store.py"
    if marked:
        _copy_lf(STORE_SRC, dst)
    else:
        _write_lf(dst, UNMARKED_STORE)
    if aged:
        _age(dst)


def _migrated(fake: Fake) -> None:
    """A server already on the #36 layout: marker code installed, the store
    (with its WAL sidecars) at $APP_DIR/logs."""
    _old_release(fake)
    (fake.app / "sespy_app" / "logs").rename(fake.app / "logs")   # the b"DB" store ...
    for name, data in APP_STORE.items():                         # ... becomes the full one
        fake.put(f"logs/{name}", data)
    _install_store(fake)


def _assert_app_store(fake: Fake) -> None:
    for name, data in APP_STORE.items():
        assert (fake.app / "logs" / name).read_bytes() == data, name


def _mvs(fake: Fake) -> list[str]:
    log = fake.stubs / "mv.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _store_mvs(fake: Fake) -> list[str]:
    """Traced mv's that move a feedback store (a logs/ dir), not set-asides."""
    return [m for m in _mvs(fake) if "logs" in m and "logs.rescued-" not in m]


def _load_installed_store(fake: Fake, monkeypatch, name: str):
    monkeypatch.delenv("SESPY_FEEDBACK_DB", raising=False)
    spec = importlib.util.spec_from_file_location(name, fake.app / "sespy_app" / "feedback_store.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_store_move_deferred_until_marker_installed(fake, monkeypatch):
    """Run 1 ships the marker over pre-#36 code: today's behaviour, no move.
    Run 2 (the marker is now installed) moves sespy_app/logs to $APP_DIR/logs
    once, before any rename, rows intact; the installed module reads it."""
    _old_release(fake)
    _install_store(fake, marked=False)
    _stage_store(fake)
    # real SQLite rows (written with this repo's module, explicit path)
    from sespy_app import feedback_store as writer
    shutil.rmtree(fake.app / "sespy_app" / "logs")
    db = fake.app / "sespy_app" / "logs" / "feedback.db"
    writer.add("row one", 4, "general", db_path=db)
    writer.add("row two", 2, "bug", db_path=db)
    before = {p.name: p.read_bytes() for p in db.parent.iterdir()}

    _ok(fake.run(STUB_SSH_PRELUDE=MV_TRACED), fake)
    assert "stays in the package" in fake.out, fake.out
    assert not (fake.app / "logs").exists(), "moved while pre-marker code was live"
    assert {p.name: p.read_bytes() for p in db.parent.iterdir()} == before
    assert _store_mvs(fake) == ["-T sespy_app/logs sespy_app.incoming/logs"]
    assert STORE_MARKER in (fake.app / "sespy_app" / "feedback_store.py").read_text(encoding="utf-8")

    (fake.stubs / "mv.log").unlink()
    _age(fake.app / "sespy_app" / "feedback_store.py")   # the marker release has been live for a while
    _ok(fake.run(STUB_SSH_PRELUDE=MV_TRACED), fake)
    assert "moved from sespy_app/logs to" in fake.out, fake.out
    home = fake.app / "logs"
    assert {p.name: p.read_bytes() for p in home.iterdir()} == before
    assert not (fake.app / "sespy_app" / "logs").exists()
    assert _rescued(fake) == []
    mvs = _mvs(fake)
    assert _store_mvs(fake) == ["-T sespy_app/logs logs"], mvs
    assert mvs.index("-T sespy_app/logs logs") < mvs.index("-T sespy_app sespy_app.old")
    installed = _load_installed_store(fake, monkeypatch, "fs_installed")
    assert installed.db_path() == home / "feedback.db"
    assert [r["message"] for r in installed.list_entries()] == ["row two", "row one"]


def test_repeat_deploy_after_migration_moves_no_store(fake):
    _migrated(fake)
    _stage_store(fake)
    _ok(fake.run(STUB_SSH_PRELUDE=MV_TRACED), fake)
    assert _store_mvs(fake) == [], _mvs(fake)
    _assert_app_store(fake)
    assert not (fake.app / "sespy_app" / "logs").exists()
    assert _rescued(fake) == []
    assert (fake.app / "restart.txt").is_file()
    assert '__version__ = "1.0.0"' in (fake.app / "sespy_app" / "__init__.py").read_text()


@pytest.mark.parametrize("when", ["before_deploy", "during_swap"])
def test_stray_package_store_after_migration_is_set_aside(fake, when):
    """After the migration a sespy_app/logs (from a worker that outlived two
    deploys) is a stray: set aside, never moved over or into the live store."""
    _migrated(fake)
    _stage_store(fake)
    prelude = MV_TRACED
    if when == "before_deploy":
        fake.put("sespy_app/logs/feedback.db", STRAY_DB)
        fake.put("sespy_app.old/logs/feedback.db", b"OLD-STRAY")
        strays = sorted([STRAY_DB, b"OLD-STRAY"])
    else:
        prelude = ("mv() { " + MV_TRACE + '; command mv "$@" || return; '
                   'if [ "$*" = "-T sespy_app.incoming sespy_app" ]; then '
                   "mkdir -p sespy_app/logs && printf LATE-STRAY > sespy_app/logs/feedback.db; fi; }")
        strays = [b"LATE-STRAY"]
    _ok(fake.run(STUB_SSH_PRELUDE=prelude), fake)
    _assert_app_store(fake)
    assert not (fake.app / "sespy_app" / "logs").exists()
    assert sorted((r / "feedback.db").read_bytes() for r in _rescued(fake)) == strays
    assert not any(m.endswith(" logs") for m in _store_mvs(fake)), _mvs(fake)
    assert (fake.app / "restart.txt").is_file()


def test_app_logs_without_store_aborts_before_any_change(fake):
    """The store should migrate, but an unknown $APP_DIR/logs (no feedback.db)
    is in the way: abort before upload, nothing changed, nothing merged."""
    _old_release(fake)
    _install_store(fake)
    _stage_store(fake)
    fake.put("logs/unrelated.txt", "not ours")
    before = _server_snapshot(fake)
    cp = fake.run()
    assert cp.returncode == 2, fake.out
    assert "holds no feedback.db" in fake.out and "nothing was changed" in fake.out, fake.out
    assert fake.incoming_scps() == []
    assert not any(SWAP_APP in c for c in fake.calls("ssh"))
    assert _server_snapshot(fake) == before


def test_store_at_app_logs_beside_monolith_aborts(fake):
    """The genuine old layout (no sespy_app/ installed): a store at
    $APP_DIR/logs is a stray after a monolith rollback; abort, change nothing,
    point at the rollback rerun that sets it aside."""
    fake.old_layout(db=b"MONOLITH-DB")
    fake.put("logs/feedback.db", b"STRAY-APP-LOGS")
    _stage_store(fake)
    before = _server_snapshot(fake)
    cp = fake.run()
    assert cp.returncode == 2, fake.out
    assert "beside the monolith" in fake.out and "rollback_to_monolith.sh --run" in fake.out, fake.out
    assert _server_snapshot(fake) == before


def test_half_cutover_with_migrated_store_completes(fake):
    """A monolith rollback stopped after its v1.17.x deploy, with the store
    already migrated: sespy_app/ (marker code) is installed, $APP_DIR/logs is
    the live store, the monolith wrote a fresh sespy/logs. A deploy finishes
    the cutover, keeps $APP_DIR/logs and sets the monolith's store aside."""
    _split_with_app_dir_store(fake)
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy/logs/feedback.db", b"FRESH-MONOLITH-DB")
    _stage_store(fake)
    _ok(fake.run(), fake)
    assert (fake.app / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert (fake.app / "logs" / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert not (fake.app / "sespy" / "modules").exists()
    assert not (fake.app / "sespy" / "logs").exists()
    assert not (fake.app / "sespy_app" / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"FRESH-MONOLITH-DB"
    assert (fake.app / "restart.txt").is_file()


@pytest.mark.parametrize("late_worker", [False, True], ids=["plain", "worker_recreates_app_logs"])
def test_rollback_to_unmarked_tree_moves_store_into_package(fake, late_worker):
    """deploy.sh --rollback with DEPLOY_REPO_ROOT at a pre-#36 tag: that code
    reads only sespy_app/logs, so the store moves back into the package."""
    _migrated(fake)
    _stage_store(fake, marked=False)
    prelude = MV_TRACED
    if late_worker:
        prelude = ("mv() { " + MV_TRACE + '; command mv "$@" || return; '
                   'if [ "$*" = "-T logs sespy_app.incoming/logs" ]; then '
                   "mkdir -p logs && printf RACE > logs/feedback.db; fi; }")
    _ok(fake.run("--rollback", STUB_SSH_PRELUDE=prelude), fake)
    for name, data in APP_STORE.items():
        assert (fake.app / "sespy_app" / "logs" / name).read_bytes() == data, name
    assert not (fake.app / "logs").exists()
    mvs = _mvs(fake)
    assert _store_mvs(fake) == ["-T logs sespy_app.incoming/logs"], mvs
    assert mvs.index("-T logs sespy_app.incoming/logs") < mvs.index("-T sespy_app.incoming sespy_app")
    rescued = _rescued(fake)
    if late_worker:
        assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"RACE"
    else:
        assert rescued == []
    assert (fake.app / "sespy_app" / "feedback_store.py").read_text() == UNMARKED_STORE


def _assert_migrated_release_back(fake: Fake) -> None:
    assert (fake.app / "sespy_app" / "old_app.py").exists(), "old sespy_app not restored"
    assert "0.9.0" in (fake.app / "sespy_app" / "__init__.py").read_text()
    assert STORE_MARKER in (fake.app / "sespy_app" / "feedback_store.py").read_text(encoding="utf-8")
    assert (fake.app / "sespy" / "old_lib.py").exists(), "old sespy not restored"
    assert (fake.app / "app.py").read_text() == "print('old app')\n"
    assert not (fake.app / "restart.txt").exists()
    _assert_app_store(fake)


@pytest.mark.parametrize("staged", ["marked", "unmarked"])
def test_failed_swap_after_migration_keeps_store(fake, staged):
    """app.py's rename fails after both pairs went in: the previous release
    comes back and the store is (back) at $APP_DIR/logs with its bytes, both
    when the swap left it alone and when a rollback had moved it."""
    _migrated(fake)
    _stage_store(fake, marked=staged == "marked")
    cp = fake.run(STUB_SSH_PRELUDE=_APP_PY_RENAME_FAILS)
    assert cp.returncode == 9, fake.out
    assert "previous release was restored" in fake.out, fake.out
    _assert_migrated_release_back(fake)
    assert not (fake.app / "sespy_app" / "logs").exists()
    assert _rescued(fake) == []
    # a plain rerun completes from that state, store untouched
    _ok(fake.run(), fake)
    if staged == "marked":
        _assert_app_store(fake)
    else:
        for name, data in APP_STORE.items():
            assert (fake.app / "sespy_app" / "logs" / name).read_bytes() == data, name


def test_failed_swap_after_migration_sets_worker_stray_aside(fake):
    """A pre-marker worker recreates sespy_app/logs right after the app rename,
    so the pair's second rename fails: undo restores the old release, the
    stray goes aside, the migrated store is untouched."""
    _migrated(fake)
    _stage_store(fake)
    cp = fake.run(STUB_SSH_PRELUDE=_worker_recreates("sespy_app"))
    assert cp.returncode == 9, fake.out
    _assert_migrated_release_back(fake)
    assert not (fake.app / "sespy_app" / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"WORKER", rescued


def test_gitignore_has_root_logs():
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/logs/" in lines


def _split_with_app_dir_store(fake: Fake) -> None:
    """The split layout after the #36 migration: the live store at $APP_DIR/logs."""
    fake.new_layout()
    _install_store(fake)
    fake.put("logs/feedback.db", LIVE_DB)
    fake.put("logs/feedback.db-wal", LIVE_WAL)
    fake.put("logs/feedback.db-shm", LIVE_SHM)
    fake.put("app.py", "from sespy_app.app import app\n")


@pytest.mark.parametrize("package_stray", [False, True], ids=["plain", "package_stray"])
def test_rollback_to_monolith_moves_store_from_app_logs(fake, package_stray):
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_app_dir_store(fake)
    if package_stray:
        fake.put("sespy_app/logs/feedback.db", STRAY_DB)
    _ok(_rollback(fake, mono, "--run"), fake)
    logs = fake.app / "sespy" / "logs"
    assert (logs / "feedback.db").read_bytes() == LIVE_DB
    assert (logs / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert (logs / "feedback.db-shm").read_bytes() == LIVE_SHM
    assert not (fake.app / "logs").exists()
    assert not (fake.app / "sespy_app").exists()
    assert not (fake.app / "sespy_app.retired").exists()
    want = [b"FRESH-MONOLITH-DB"] + ([STRAY_DB] if package_stray else [])
    assert sorted((r / "feedback.db").read_bytes() for r in _rescued(fake)) == sorted(want)
    assert (fake.app / "restart.txt").is_file()


def test_rollback_to_monolith_resumes_with_store_still_at_app_logs(fake):
    """The chain died right after the retire rename: the store is still in
    $APP_DIR/logs. The rerun hands it to sespy/logs."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_app_dir_store(fake)
    (fake.app / "sespy_app").rename(fake.app / "sespy_app.retired")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert not (fake.app / "logs").exists()
    assert not (fake.app / "sespy_app.retired").exists()
    assert _rescued(fake) == []


def test_rollback_to_monolith_rerun_sets_recreated_app_logs_aside(fake):
    """After a completed rollback a split worker recreated $APP_DIR/logs: a
    rerun keeps the live sespy/logs and sets the stray aside. A logs/ dir
    without feedback.db is not a store and is left alone."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _monolith_with_live_store(fake)
    fake.put("logs/feedback.db", STRAY_DB)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB
    assert not (fake.app / "logs").exists()

    fake.put("logs/unrelated.txt", "not a store")
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    assert (fake.app / "logs" / "unrelated.txt").read_text() == "not a store"
    assert len(_rescued(fake)) == 1


OLD_TAG_MANUAL = "[ -f logs/feedback.db ] && [ ! -e sespy_app/logs ] && mv -T logs sespy_app/logs"


def test_rollback_md_old_tag_manual_step_works(fake):
    """ROLLBACK.md section A's command for running an OLD tag's own deploy.sh
    moves the whole store back into the package, and is a no-op otherwise."""
    assert f"`{OLD_TAG_MANUAL}`" in (ROOT / "deploy" / "ROLLBACK.md").read_text(encoding="utf-8")
    _migrated(fake)
    assert _remote(fake, OLD_TAG_MANUAL).returncode == 0
    for name, data in APP_STORE.items():
        assert (fake.app / "sespy_app" / "logs" / name).read_bytes() == data, name
    assert not (fake.app / "logs").exists()
    before = _server_snapshot(fake)
    assert _remote(fake, OLD_TAG_MANUAL).returncode != 0   # nothing to move
    assert _server_snapshot(fake) == before


@pytest.mark.parametrize("age, env, moves", [
    (60, {}, False),                                          # 1 h: pre-marker sessions may live
    (1500, {}, True),                                         # past the 24 h default
    (60, {"DEPLOY_STORE_MIGRATE_MIN_AGE_MIN": "30"}, True),   # override
], ids=["too_young", "old_enough", "override"])
def test_store_move_waits_for_marker_code_age(fake, age, env, moves):
    """The store moves only once the installed marker code has been live long
    enough (DEPLOY_STORE_MIGRATE_MIN_AGE_MIN, default 1440 min) for the
    sessions still on pre-marker code, whose path is fixed, to drain."""
    _old_release(fake)
    _install_store(fake, aged=False)
    _age(fake.app / "sespy_app" / "feedback_store.py", age)
    _stage_store(fake)
    _ok(fake.run(STUB_SSH_PRELUDE=MV_TRACED, **env), fake)
    if moves:
        assert (fake.app / "logs" / "feedback.db").read_bytes() == b"DB"
        assert _store_mvs(fake) == ["-T sespy_app/logs logs"], _mvs(fake)
    else:
        assert "stays in the package" in fake.out and "1440 min" in fake.out, fake.out
        assert not (fake.app / "logs").exists()
        assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"
        assert _store_mvs(fake) == ["-T sespy_app/logs sespy_app.incoming/logs"], _mvs(fake)


def test_bad_migrate_min_age_aborts_before_any_remote_call(fake):
    cp = fake.run(DEPLOY_STORE_MIGRATE_MIN_AGE_MIN="1d")
    assert cp.returncode == 2, fake.out
    assert "whole number of minutes" in fake.out
    assert fake.calls("ssh") == [] and fake.calls("scp") == []


def test_app_logs_store_beside_pre_marker_code_is_set_aside(fake):
    """Pre-marker code is installed and reads only sespy_app/logs: a
    logs/feedback.db beside it is not the store, even with marker code
    staged. It is set aside; the package store stays live."""
    _old_release(fake)
    _install_store(fake, marked=False)
    fake.put("logs/feedback.db", STRAY_DB)
    _stage_store(fake)
    _ok(fake.run(), fake)
    assert (fake.app / "sespy_app" / "logs" / "feedback.db").read_bytes() == b"DB"
    assert not (fake.app / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB
    assert "is not the store" in fake.out, fake.out


def test_rollback_to_monolith_ignores_app_logs_beside_pre_marker_code(fake):
    """The retired code has no marker, so it read sespy_app/logs: that is the
    live store; a logs/feedback.db beside it is set aside."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    _split_with_live_store(fake)
    _install_store(fake, marked=False)
    fake.put("logs/feedback.db", STRAY_DB)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_FRESH="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert (fake.app / "sespy" / "logs" / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert not (fake.app / "logs").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB


def test_rollback_to_monolith_interrupted_rerun_hands_over_app_logs(fake):
    """The chain died between the retire rename and b2, and a pre-marker
    worker's stray sespy_app/logs went into .retired with the package. Only a
    deploy creates logs/feedback.db, so the rerun treats logs/ as the store:
    it reaches sespy/logs and the retired stray is set aside."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    fake.put("sespy_app.retired/__init__.py", '__version__ = "1.0.0"\n')
    _copy_lf(STORE_SRC, fake.app / "sespy_app.retired" / "feedback_store.py")
    fake.put("sespy_app.retired/logs/feedback.db", STRAY_DB)
    fake.put("logs/feedback.db", LIVE_DB)
    fake.put("logs/feedback.db-wal", LIVE_WAL)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_APPLY="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert (fake.app / "sespy" / "logs" / "feedback.db-wal").read_bytes() == LIVE_WAL
    assert not (fake.app / "logs").exists()
    assert not (fake.app / "sespy_app.retired").exists()
    rescued = _rescued(fake)
    assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == STRAY_DB


def test_rollback_to_monolith_hands_over_app_logs_beside_markerless_code(fake):
    """Marker-less code installed, no sespy_app/logs, the store at logs/ (an
    older tag's own deploy.sh left it there): it is the store and is handed
    to sespy/logs, not set aside."""
    _with_rollback(fake)
    mono = _build_mono(fake.base / "mono")
    fake.new_layout()
    _install_store(fake, marked=False)
    fake.put("logs/feedback.db", LIVE_DB)
    _ok(_rollback(fake, mono, "--run", STUB_MONO_FRESH="0"), fake)
    assert (fake.app / "sespy" / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert not (fake.app / "logs").exists()
    assert _rescued(fake) == []


def test_directory_named_feedback_db_is_not_the_store(fake):
    """An app-dir logs/feedback.db that is not a regular file is not the
    store (the app's is_file() agrees): with a migration due it is an
    obstruction, so the deploy aborts before any change; the package store
    is never set aside in its favour."""
    _old_release(fake)
    _install_store(fake)
    _stage_store(fake)
    (fake.app / "logs" / "feedback.db").mkdir(parents=True)
    before = _server_snapshot(fake)
    cp = fake.run()
    assert cp.returncode == 2, fake.out
    assert "holds no feedback.db" in fake.out, fake.out
    assert _server_snapshot(fake) == before
    assert (fake.app / "logs" / "feedback.db").is_dir()


def test_half_cutover_with_store_and_restorable_old_package(fake):
    """A redeploy over a half-done cutover (monolith sespy/, store at
    $APP_DIR/logs) died with sespy_app renamed to sespy_app.old: that is the
    split layout, not a monolith. The rerun restores it and completes."""
    _split_with_app_dir_store(fake)
    fake.put("sespy/__init__.py", '__version__ = "1.17.1"\n')
    fake.put("sespy/modules/__init__.py", "")
    (fake.app / "sespy_app").rename(fake.app / "sespy_app.old")
    _stage_store(fake)
    _ok(fake.run(), fake)
    assert "beside the monolith" not in fake.out
    assert (fake.app / "logs" / "feedback.db").read_bytes() == LIVE_DB
    assert not (fake.app / "sespy" / "modules").exists()
    assert not (fake.app / "sespy_app.old").exists()
    assert '__version__ = "1.0.0"' in (fake.app / "sespy_app" / "__init__.py").read_text()


@pytest.mark.parametrize("worker", [False, True], ids=["quiet", "worker_wrote"])
def test_rollback_dying_after_store_handoff_is_repaired(fake, worker):
    """A rollback (staged code without the marker) dies right after
    mv -T logs sespy_app.incoming/logs, before any rename; a marker worker may
    then create sespy_app/logs. The record .feedback-store-handoff lets the
    rerun's step 3 put the ORIGINAL back (the worker's store goes aside), and
    the rerun then hands it to the old package."""
    _migrated(fake)
    _stage_store(fake, marked=False)
    write = "mkdir -p sespy_app/logs && printf WORKER > sespy_app/logs/feedback.db; " if worker else ""
    prelude = ('mv() { command mv "$@" || return; '
               'if [ "$*" = "-T logs sespy_app.incoming/logs" ]; then ' + write + "exit 1; fi; }")
    cp = fake.run("--rollback", STUB_SSH_PRELUDE=prelude)
    assert cp.returncode != 0, fake.out
    assert (fake.app / ".feedback-store-handoff").exists()
    assert (fake.app / "sespy_app.incoming" / "logs" / "feedback.db").read_bytes() == APP_STORE["feedback.db"]
    _ok(fake.run("--rollback"), fake)
    for name, data in APP_STORE.items():
        assert (fake.app / "sespy_app" / "logs" / name).read_bytes() == data, name
    assert not (fake.app / "logs").exists()
    assert not (fake.app / ".feedback-store-handoff").exists()
    rescued = _rescued(fake)
    if worker:
        assert len(rescued) == 1 and (rescued[0] / "feedback.db").read_bytes() == b"WORKER", rescued
    else:
        assert rescued == []
    assert (fake.app / "sespy_app" / "feedback_store.py").read_text() == UNMARKED_STORE


def test_undo_swap_failure_keeps_handoff_record():
    """undo_swap must clear .feedback-store-handoff only after its own chain
    succeeded: a `;` before the rm would hide a failed undo (exit 9 instead of
    10) and delete the record the next run needs to put the store back."""
    text = (Path(__file__).resolve().parents[1] / "deploy" / "deploy.sh").read_text(encoding="utf-8")
    body = text.split("undo_swap() {", 1)[1].split("\n}", 1)[0]
    tail = body.rstrip().splitlines()[-2:]
    assert tail[0].strip() == "fi &&", tail
    assert tail[1].strip() == "rm -f .feedback-store-handoff", tail


def test_handoff_record_acted_on_only_beside_marker_code():
    """A stale handoff record must not move a store to $APP_DIR/logs while the
    installed code cannot read it there."""
    text = (Path(__file__).resolve().parents[1] / "deploy" / "deploy.sh").read_text(encoding="utf-8")
    assert "if [ -e sespy_app.incoming/logs ] && $INSTALLED_MARKED; then" in text

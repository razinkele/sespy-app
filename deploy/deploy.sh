#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Deploy the SESPy app (sespy_app) and its pinned SESPy library to a Shiny
# Server app directory via scp.
#
# Ships ONLY the runtime files — app.py, sespy_app/, data/, www/,
# environment.yml, pyproject.toml, README/CHANGELOG, docs/MANUAL.md +
# docs/screenshots/ — plus the library package sespy/, vendored from the
# DEPLOY_LIBRARY_ROOT checkout, to $APP_DIR on $SERVER, excluding
# caches/tests/docs/build; then touches restart.txt so Shiny Server reloads the
# app on the next request.
#
# Before staging, DEPLOY_LIBRARY_ROOT must be a clean checkout exactly at the
# tag the app's pyproject.toml pins (sespy @ ...@vX.Y.Z), with a matching
# sespy/__init__.py __version__; anything else aborts before any remote call.
#
# Before uploading, a live reference-data pre-flight (K1 spec 4.8) reads the
# server's $APP_DIR/server_settings.env, fetches the live R data files it
# points at into the stage and runs the LIBRARY's tests/parity/check_live.py on
# them. A structural problem aborts the deploy before anything on the server
# changes. Both packages are uploaded as sespy_app.incoming and sespy.incoming
# and swapped in with rename pairs in ONE remote command, sespy_app first, so a
# worker never sees a half-copied package (K1 spec 4.10); between the renames
# of a pair that package is briefly absent. A rerun recovers an interrupted
# swap in step 3, after the step-2 pre-flight (skip it with
# SESPY_SKIP_LIVE_CHECK if it is what blocks the rerun).
#
# Feedback store (spec 9; razinkele/SESPy#36): the server owns the store, a
# logs/ directory holding feedback.db plus its SQLite WAL sidecars
# feedback.db-wal / feedback.db-shm. The unit moved is always the whole logs/
# directory, never feedback.db alone. Its home is $APP_DIR/logs, OUTSIDE the
# swapped packages, once migrated; before that it is sespy_app/logs, which
# the swap carries into sespy_app.incoming (a worker writing in that window
# recreated a store at the old path: #36). The move to $APP_DIR/logs is
# deferred: it happens only when the INSTALLED (live)
# sespy_app/feedback_store.py already carries the marker line
#   # feedback-store-home: app-dir
# (that code resolves the store per call, so its workers follow the move),
# the staged one does too, AND the installed copy is at least
# DEPLOY_STORE_MIGRATE_MIN_AGE_MIN minutes old on the server (default 1440 =
# 24 h). Every deploy re-uploads that file and scp stamps the deploy time, so
# this measures the time since the LAST deploy (with no deploy in between),
# which is at least as long as the marker code has been live: conservative,
# and enough for sessions still on pre-marker code, whose path is fixed at
# import, to drain. Until then the deploy keeps the old behaviour and says
# so; set the variable lower to force the move once old sessions have
# ended. Once
# $APP_DIR/logs/feedback.db is the store the swap never moves it, and a
# sespy_app/logs that appears is a stray, set aside. A logs/feedback.db is
# only taken as the store when the installed code has the marker or there is
# no sespy_app/logs; with pre-marker code installed and both present, the
# live code can only read sespy_app/logs, so logs/ is set aside. A deploy of
# code WITHOUT the marker (a rollback to a pre-#36 tag) moves $APP_DIR/logs
# back into sespy_app.incoming/logs, as before. An $APP_DIR/logs without
# feedback.db where the store should move aborts the deploy before any
# rename. "Is the store" always means a regular file
# logs/feedback.db (the app's is_file()). A site that sets SESPY_FEEDBACK_DB
# for the workers manages its own store: the app then never reads either
# default path, and this script (which cannot see the workers' environment)
# moves only the default store. Keep such a path outside sespy_app/.
# The first deploy
# onto the pre-split layout (sespy/ = monolith, owning sespy/logs/) moves
# sespy/logs once into the new sespy_app/; if both sespy/logs and
# sespy_app/logs exist in that layout the deploy aborts before any rename
# (unless sespy_app/__init__.py is installed: a half-done cutover, whose
# sespy/logs is moved aside and the cutover finished). No feedback store is
# ever deleted: a stranded one is kept as $APP_DIR/logs.rescued-<timestamp>.
#
# Prerequisites:
#   * passwordless (key-based) SSH to $SERVER for the deploy user
#   * $APP_DIR writable by that user (here: razinka & shiny both have write)
#   * the server already has a Python env with the SESPy deps and shiny-server
#     configured to run this app's app.py (this script ships code, not the env;
#     rebuild the env from the shipped environment.yml if it changed)
#
# Config: set DEPLOY_SERVER, DEPLOY_DIR and DEPLOY_LIBRARY_ROOT in a gitignored
# deploy/config.env (copy deploy/config.env.example), or pass them as env vars.
# The real host/path are intentionally NOT hard-coded here so this script is
# safe in a public repo.
# NOTE: deploy/config.env is sourced AFTER the environment, so its values win
# over env vars of the same name — except DEPLOY_LIBRARY_ROOT, where a
# non-empty env value wins (a rollback names an older library for one run).
#
# Required setting:
#   DEPLOY_LIBRARY_ROOT  ABSOLUTE path to a SESPy library checkout at the tag
#                      the app's pyproject.toml pins (e.g. v1.18.0), with a
#                      clean working tree. Its sespy/ is vendored as
#                      $APP_DIR/sespy and its tests/parity/check_live.py runs
#                      the pre-flight.
#
# Optional settings (config.env or env):
#   DEPLOY_MOSAIC_DIR  MosaicSES app dir on the same server; its restart.txt is
#                      touched too, so MosaicSES reloads the swapped sespy/ and
#                      sespy_app/ (it symlinks both).
#   DEPLOY_REPO_ROOT   deploy this sespy-app checkout instead of the script's
#                      own repo (rollback: deploy a worktree of an older app
#                      tag with the CURRENT script). Use an ABSOLUTE path: a
#                      relative one resolves against the caller's current
#                      directory, not the repo. Pass it per run; never leave it
#                      set in config.env, or every normal deploy ships that tree.
#   DEPLOY_STORE_MIGRATE_MIN_AGE_MIN  minutes the installed marker code must
#                      have been live before the feedback store moves to
#                      $APP_DIR/logs, measured from the last deploy (default
#                      1440; whole minutes, 0 = no wait).
#   DEPLOY_SUDO_TEST   1 = check live-file readability with `sudo -n -u shiny`
#                      (a denied sudo can raise auth alerts; default is stat).
#   SESPY_PY           python command for check_live.py
#                      (default: micromamba run -n shiny python).
#
# Environment only (read before config.env is sourced; setting it there does
# nothing):
#   SESPY_SKIP_LIVE_CHECK="<reason>"  skip the live pre-flight entirely. The
#                      reason must be non-empty: set-but-empty counts as unset
#                      and the pre-flight runs.
#
# Usage (run from anywhere; the script resolves the repo root):
#   deploy/deploy.sh               # normal deploy, gated by check_live.py
#   deploy/deploy.sh --rollback    # never gated: check_live.py --warn-only
#
# Rollback to an older app tag, app version to app version (always with the
# CURRENT script; the library checkout must be at the tag that older app pins):
#   git worktree add /abs/path/sespy-app-rollback v1.0.0
#   git -C /abs/path/SESPy worktree add /abs/path/sespy-lib-rollback v1.18.0
#   DEPLOY_REPO_ROOT=/abs/path/sespy-app-rollback \
#   DEPLOY_LIBRARY_ROOT=/abs/path/sespy-lib-rollback deploy/deploy.sh --rollback
# A pre-split monolith tag (SESPy <= v1.17.x, no sespy_app/) cannot be deployed
# by this script; it aborts before staging.
# ---------------------------------------------------------------------------

# --- settings-file parse rule ------------------------------------------------
# Mirrors sespy/r_kb.py::parse_settings_text + override_dir_from (with no env
# override) exactly; tests/test_deploy_script.py checks both over one case table.
DEFAULT_R_DATA_DIR="/srv/shiny-server/marinesabres/data"

# stdin: the settings file text. Prints the raw value of the LAST line that
# starts with "SESPY_R_DATA_DIR=" (no leading whitespace), with surrounding
# whitespace stripped; returns 1 when no line matches. Never sources the file.
# Python's str.splitlines() also breaks lines on CR, VT, FF and FS/GS/RS, and
# the app reads the file as utf-8-sig (a leading BOM is dropped).
settings_raw_value() {
  local LC_ALL=C line value="" found=1 first=1
  while IFS= read -r line || [ -n "$line" ]; do
    if [ "$first" = 1 ]; then
      line="${line#$'\xef\xbb\xbf'}"
      first=0
    fi
    case "$line" in
      SESPY_R_DATA_DIR=*) value="${line#SESPY_R_DATA_DIR=}"; found=0 ;;
    esac
  done < <(tr '\r\013\014\034\035\036' '\n\n\n\n\n\n')
  [ "$found" -eq 0 ] || return 1
  # Python's str.strip() whitespace, ASCII part: space, TAB, LF, VT, FF, CR and
  # FS/GS/RS/US (0x1c-0x1f; the first three already split lines above).
  # Known difference: non-ASCII whitespace that Python also strips or splits on
  # (U+0085, U+00A0, U+1680, U+2000-U+200A, U+2028, U+2029, U+202F, U+205F,
  # U+3000) is kept here as bytes. Such a value fails DIR validation, so the
  # deploy fails closed (missing.txt) rather than checking a different dir.
  local ws=$' \t\n\v\f\r\034\035\036\037'
  while [ -n "$value" ] && [[ "$ws" == *"${value:0:1}"* ]]; do value="${value:1}"; done
  while [ -n "$value" ] && [[ "$ws" == *"${value: -1}"* ]]; do value="${value:0:${#value}-1}"; done
  printf '%s' "$value"
}

# $1 = "absent" (no settings file) or "present" (text on stdin).
# Prints the override directory, or nothing when the override is off.
resolve_override_dir() {
  local raw
  if [ "$1" = absent ]; then
    printf '%s' "$DEFAULT_R_DATA_DIR"
    return 0
  fi
  if ! raw="$(settings_raw_value)"; then
    printf '%s' "$DEFAULT_R_DATA_DIR"
    return 0
  fi
  case "${raw,,}" in
    "" | off) return 0 ;;
  esac
  printf '%s' "$raw"
}

# Same rule as check_live.py: absolute, and only [A-Za-z0-9._/@+-] (scp may
# hand the remote path to a shell, so never fetch an odd path).
is_safe_remote_dir() {
  local LC_ALL=C re='^/[A-Za-z0-9._/@+-]+$'
  [[ "$1" =~ $re ]]
}

# Sourced (by the parity test) for the functions above only.
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  return 0
fi
# -----------------------------------------------------------------------------

set -euo pipefail

ROLLBACK=0
for arg in "$@"; do
  case "$arg" in
    --rollback) ROLLBACK=1 ;;
    *) echo "usage: deploy/deploy.sh [--rollback]" >&2; exit 2 ;;
  esac
done
SKIP_LIVE=0
if [ -n "${SESPY_SKIP_LIVE_CHECK:-}" ]; then
  SKIP_LIVE=1
  echo "==> skipping live check: ${SESPY_SKIP_LIVE_CHECK}"
elif [ -n "${SESPY_SKIP_LIVE_CHECK+x}" ]; then
  echo "    ! SESPY_SKIP_LIVE_CHECK is set but empty; a reason is required, so the live check runs" >&2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# A non-empty DEPLOY_LIBRARY_ROOT from the environment beats config.env (the
# one exception to "config.env wins"), so a rollback can name the older
# library tag for one run while config.env keeps the current one.
ENV_LIBRARY_ROOT="${DEPLOY_LIBRARY_ROOT:-}"
# shellcheck source=/dev/null
[ -f "$SCRIPT_DIR/config.env" ] && source "$SCRIPT_DIR/config.env"

SERVER="${DEPLOY_SERVER:?set DEPLOY_SERVER (in deploy/config.env or the env), e.g. user@host}"
APP_DIR="${DEPLOY_DIR:?set DEPLOY_DIR (in deploy/config.env or the env), e.g. /srv/shiny-server/SESPy}"

REPO_ROOT="$(cd "${DEPLOY_REPO_ROOT:-$SCRIPT_DIR/..}" && pwd)"
cd "$REPO_ROOT"

# 0. The pinned library. Every check runs before staging and before any
#    remote call, so an abort here changes nothing anywhere.
PIN="$(sed -nE '/@v[0-9]+\.[0-9]+\.[0-9]+/{s/.*@v([0-9]+\.[0-9]+\.[0-9]+).*/\1/p;q;}' pyproject.toml 2>/dev/null)" \
  || PIN=""
if [ -z "$PIN" ]; then
  echo "!! $REPO_ROOT/pyproject.toml pins no sespy library tag (a direct reference ending @vX.Y.Z); is this a sespy-app checkout? Aborting before upload." >&2
  exit 2
fi
if [ ! -d sespy_app ] || [ ! -f app.py ]; then
  echo "!! $REPO_ROOT has no sespy_app/ package or app.py, so it is not a sespy-app checkout (a pre-split monolith tag cannot be deployed with this script; to go back to the monolith, use deploy/rollback_to_monolith.sh, see deploy/ROLLBACK.md section B). Aborting before upload." >&2
  exit 2
fi
LIB="${ENV_LIBRARY_ROOT:-${DEPLOY_LIBRARY_ROOT:-}}"
lib_abort() {
  echo "!! DEPLOY_LIBRARY_ROOT${LIB:+=$LIB} must be a clean checkout of the sespy library at tag v$PIN (pinned in $REPO_ROOT/pyproject.toml): $1. Aborting before upload." >&2
  exit 2
}
[ -n "$LIB" ] || lib_abort "it is not set (env or deploy/config.env)"
case "$LIB" in
  /* | [A-Za-z]:[/\\]*) ;;
  *) lib_abort "it is not an absolute path" ;;
esac
[ -d "$LIB" ] || lib_abort "no such directory"
LIB="$(cd "$LIB" && pwd)"
lib_tag="$(git -C "$LIB" describe --tags --exact-match 2>/dev/null | tr -d '\r')" || lib_tag=""
if [ "$lib_tag" != "v$PIN" ]; then
  if [ -n "$lib_tag" ]; then
    lib_abort "HEAD is tagged $lib_tag"
  else
    lib_abort "HEAD is not exactly on a tag (git describe --tags --exact-match failed)"
  fi
fi
lib_status="$(git -C "$LIB" status --porcelain 2>/dev/null)" || lib_abort "git status failed"
[ -z "$lib_status" ] || lib_abort "the working tree is not clean (git status --porcelain is not empty)"
lib_version="$(sed -nE "/^__version__/{s/^__version__[[:space:]]*=[[:space:]]*['\"]([^'\"]*)['\"].*/\\1/p;q;}" \
  "$LIB/sespy/__init__.py" 2>/dev/null | tr -d '\r')" || lib_version=""
[ "$lib_version" = "$PIN" ] || lib_abort "sespy/__init__.py has __version__ '$lib_version'"

# Native Windows python (micromamba.exe) does not understand MSYS /tmp/... paths.
native_path() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi
}
CHECK_LIVE="$LIB/tests/parity/check_live.py"
run_check_live() {
  # SESPY_PY is word-split on purpose (default is a multi-word command).
  # shellcheck disable=SC2086
  PYTHONPATH="$(native_path "$LIB")" ${SESPY_PY:-micromamba run -n shiny python} \
    "$(native_path "$CHECK_LIVE")" "$@"
}

# Runtime files to ship. Anything not listed (tests/, docs/, build/, dist/,
# .git/, *.egg-info/, LITERATURE/, .superpowers/) is intentionally excluded.
# README.md + CHANGELOG.md are runtime docs: the About modal renders them via
# read_project_doc(), so they must ship with the app (not just dev metadata).
# The library package sespy/ is staged from $LIB below, never from this repo.
RUNTIME=(app.py sespy_app data www environment.yml pyproject.toml README.md CHANGELOG.md)

VERSION="$(git describe --tags --always 2>/dev/null || echo unknown)"
echo "==> Deploying SESPy app ${VERSION} with sespy library v${PIN} to ${SERVER}:${APP_DIR}$([ "$ROLLBACK" = 1 ] && echo ' (rollback)')"

# 1. Stage a clean copy locally so no __pycache__/*.pyc (stale bytecode) ships.
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
for item in "${RUNTIME[@]}"; do
  if [ -e "$item" ]; then
    cp -R "$item" "$STAGE/"
  else
    echo "    ! missing '$item' — skipping" >&2
  fi
done
# The About modal's Manual tab renders docs/MANUAL.md and serves
# docs/screenshots/ as static assets; ship exactly those two, not docs/.
mkdir -p "$STAGE/docs"
cp docs/MANUAL.md "$STAGE/docs/"
cp -R docs/screenshots "$STAGE/docs/"
# The pinned library, vendored (the server has no pip install of it), taken
# from the tag itself: git status --porcelain hides ignored files, so a copy of
# the working tree could ship ignored local content under $LIB/sespy.
git -C "$LIB" archive "v$PIN" sespy | tar -x -C "$STAGE"
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$STAGE" -name '*.pyc' -delete
# Never ship a runtime feedback DB / logs. The server OWNS its feedback
# store (feedback.db, surfaced in the Feedback modal), in $APP_DIR/logs once
# migrated (#36), else in sespy_app/logs; shipping a local copy would clobber
# production feedback with dev/test entries. Where the swap (step 4) puts the
# server's store is described in the header and in step 4.
rm -rf "$STAGE/sespy/logs" "$STAGE/sespy_app/logs"
# Does the code being deployed know the store home $APP_DIR/logs (#36)? The
# same fixed line is grepped in the installed copy on the server.
STORE_MARKER='# feedback-store-home: app-dir'
STAGED_MARKER=0
if grep -qsF "$STORE_MARKER" "$STAGE/sespy_app/feedback_store.py"; then STAGED_MARKER=1; fi
MIGRATE_MIN_AGE="${DEPLOY_STORE_MIGRATE_MIN_AGE_MIN:-1440}"
case "$MIGRATE_MIN_AGE" in
  '' | *[!0-9]*)
    echo "!! DEPLOY_STORE_MIGRATE_MIN_AGE_MIN must be a whole number of minutes, not '$MIGRATE_MIN_AGE'. Aborting before upload." >&2
    exit 2
    ;;
esac

# 2. Live reference-data pre-flight (K1 spec 4.8). Nothing on the server has
#    changed yet, so an abort here leaves production untouched.
SETTINGS="$APP_DIR/server_settings.env"
if [ "$SKIP_LIVE" = 1 ]; then
  :
elif [ ! -f "$CHECK_LIVE" ]; then
  echo "==> tests/parity/check_live.py is absent from the library checkout $LIB; skipping the live fetch and check"
else
  LIVE="$STAGE/.live"
  CHECK_ARGS=(--stage "$(native_path "$STAGE")")
  [ "$ROLLBACK" = 1 ] && CHECK_ARGS+=(--warn-only)

  # 2a. Read the settings file without sourcing it: exit 3 = absent,
  #     4 = present but unreadable (same split as check_live.py --fetch).
  settings_rc=0
  settings_text="$(ssh "$SERVER" "if [ -e '$SETTINGS' ]; then cat '$SETTINGS' || exit 4; else exit 3; fi")" \
    || settings_rc=$?
  LIVE_DIR=""
  case "$settings_rc" in
    0) LIVE_DIR="$(printf '%s' "$settings_text" | resolve_override_dir present)" ;;
    3) LIVE_DIR="$(resolve_override_dir absent)" ;;
    4)
      if [ "$ROLLBACK" = 1 ]; then
        echo "    ! WARNING: $SETTINGS exists but cannot be read; live checks skipped (--rollback)" >&2
      else
        echo "!! $SETTINGS exists but cannot be read; the live override setting is unknown. Aborting before upload." >&2
        exit 2
      fi
      ;;
    *)
      if [ "$ROLLBACK" = 1 ]; then
        echo "    ! WARNING: could not read $SETTINGS over ssh (exit $settings_rc); live checks skipped (--rollback)" >&2
      else
        echo "!! could not read $SETTINGS over ssh (exit $settings_rc). Aborting before upload." >&2
        exit 2
      fi
      ;;
  esac

  if [ "$settings_rc" -ne 0 ] && [ "$settings_rc" -ne 3 ]; then
    :  # unreadable settings under --rollback: shipped-copy check only
  elif [ -z "$LIVE_DIR" ]; then
    echo "==> live override is off on the server; fetching nothing"
  else
    # 2b. Fetch each override file (names from check_live, the one allow-list)
    #     plus the optional VERSION_INFO.json one level up.
    if ! names_out="$(run_check_live --print-override-names)"; then
      if [ "$ROLLBACK" = 1 ]; then
        echo "    ! WARNING: check_live.py --print-override-names failed; live checks skipped (--rollback)" >&2
        names_out=""
      else
        echo "!! check_live.py --print-override-names failed. Aborting before upload." >&2
        exit 2
      fi
    fi
    NAMES=()
    while IFS= read -r n; do
      [ -n "$n" ] && NAMES+=("$n")
    done < <(printf '%s\n' "$names_out" | tr -d '\r')
    if [ "${#NAMES[@]}" -eq 0 ]; then
      if [ "$ROLLBACK" = 1 ]; then
        echo "    ! WARNING: check_live.py --print-override-names gave no names; live checks skipped (--rollback)" >&2
      else
        echo "!! check_live.py --print-override-names gave no names, so nothing could be checked. Aborting before upload." >&2
        exit 2
      fi
    fi

    if [ "${#NAMES[@]}" -gt 0 ]; then
      mkdir -p "$LIVE"
      while [ "${#LIVE_DIR}" -gt 1 ] && [ "${LIVE_DIR%/}" != "$LIVE_DIR" ]; do
        LIVE_DIR="${LIVE_DIR%/}"
      done
      if ! is_safe_remote_dir "$LIVE_DIR"; then
        echo "    ! SESPY_R_DATA_DIR '$LIVE_DIR' is not an absolute path of [A-Za-z0-9._/@+-]; not fetching" >&2
        printf '%s\n' "${NAMES[@]}" > "$LIVE/missing.txt"
        : > "$LIVE/perms.txt"
      else
        echo "==> fetching live reference data from ${SERVER}:${LIVE_DIR}"
        for n in "${NAMES[@]}"; do
          scp -q "$SERVER:$LIVE_DIR/$n" "$LIVE/" || echo "$n" >> "$LIVE/missing.txt"
        done
        scp -q "$SERVER:$(dirname "$LIVE_DIR")/VERSION_INFO.json" "$LIVE/" 2>/dev/null || true

        # 2c. Can user shiny read each file and traverse every parent dir?
        STAT_PATHS=()
        add_path() {
          local p
          for p in "${STAT_PATHS[@]}"; do [ "$p" = "$1" ] && return 0; done
          STAT_PATHS+=("$1")
        }
        FILES=()
        for n in "${NAMES[@]}"; do
          f="$LIVE_DIR/$n"
          FILES+=("'$f'")
          add_path "$f"
          d="$(dirname "$f")"
          while [ "$d" != "/" ]; do
            add_path "$d"
            d="$(dirname "$d")"
          done
          add_path "/"
        done
        quoted_paths="$(printf "'%s' " "${STAT_PATHS[@]}")"
        # stat -L reports a link's target, and every symlink among the files
        # and parents is named: the target's own parents are not in the list,
        # so stat cannot vouch for a linked path (razinkele/SESPy#35). The
        # sudo read test below follows links, so it is not affected.
        stat_cmd="for p in $quoted_paths; do if [ -L \"\$p\" ]; then echo \"symlink \$p\"; fi; done; stat -L -c 'stat %a %U %G %n' $quoted_paths"
        if [ "${DEPLOY_SUDO_TEST:-}" = 1 ]; then
          remote="if sudo -n -u shiny true 2>/dev/null; then
            for f in ${FILES[*]}; do
              if sudo -n -u shiny test -r \"\$f\"; then echo \"sudo-test \$f ok\"; else echo \"sudo-test \$f denied\"; fi
            done
          else $stat_cmd; fi"
        else
          remote="$stat_cmd"
        fi
        ssh "$SERVER" "$remote" > "$LIVE/perms.txt" 2>/dev/null || true
        links="$(sed -n 's/^symlink //p' "$LIVE/perms.txt" | tr -d '\r')"
        if [ -n "$links" ]; then
          what="live path(s) are symlinks, so stat cannot check that user shiny can reach their targets: $(printf '%s ' $links)"
          if [ "$ROLLBACK" = 1 ]; then
            echo "    ! WARNING: $what(continuing: --rollback)" >&2
          else
            echo "!! $what. Rerun with DEPLOY_SUDO_TEST=1 (a real read as user shiny; needs passwordless sudo -u shiny on the server, otherwise the stat check runs again), or point SESPY_R_DATA_DIR at the real path. Aborting before upload (set SESPY_SKIP_LIVE_CHECK=\"<reason>\" to override)." >&2
            exit 2
          fi
        fi
      fi
      CHECK_ARGS+=(--live "$(native_path "$LIVE")" --perms "$(native_path "$LIVE/perms.txt")")
    fi
  fi

  # 2d. Check. Structural problems abort (exit 2); --rollback never gates.
  echo "==> running check_live.py"
  check_rc=0
  run_check_live "${CHECK_ARGS[@]}" || check_rc=$?
  if [ "$check_rc" -ne 0 ]; then
    if [ "$ROLLBACK" = 1 ]; then
      echo "    ! WARNING: check_live.py exited $check_rc; continuing (--rollback)" >&2
    else
      echo "!! check_live.py exited $check_rc. Aborting before upload (set SESPY_SKIP_LIVE_CHECK=\"<reason>\" to override)." >&2
      exit "$check_rc"
    fi
  fi
fi
rm -rf "$STAGE/.live"

# 3. Recovery prologue: repair what an interrupted earlier deploy left behind,
#    then clear any half-uploaded incoming package. It covers both this
#    script's sespy_app/sespy pairs and the pre-split script's sespy pair.
#    - a package gone, or present without __init__.py, while its .old is
#      there: a swap died between a pair's two mv's; the .old comes back. A
#      non-package dir in the way (a worker recreated it, often just logs/)
#      first has its logs/ set aside to logs.rescued-<ts>, then is removed
#      with rmdir; if it holds anything else the deploy aborts naming it.
#    - logs/ in sespy_app.old, sespy_app.incoming, sespy.old or
#      sespy.incoming: a swap died after moving the logs. A directory that
#      still holds logs/ is NEVER deleted with them: the logs go back to the
#      feedback store's home, or, when a worker has already recreated
#      <home>/logs (feedback_store mkdirs it on every call), aside to
#      $APP_DIR/logs.rescued-<timestamp> with a warning. The home is "."
#      ($APP_DIR/logs) once the store has migrated there (#36:
#      $APP_DIR/logs/feedback.db exists), so any such logs/ is a stray and
#      goes aside; else sespy_app once that package exists, else (the
#      pre-split layout) sespy,
#      whose logs the swap's one-time migration then moves; a bare
#      sespy_app/ holding only logs/ is never created, since MosaicSES
#      symlinks sespy_app and would import it as an empty package.
#    - .deploy-keep/logs: the pre-K1 script died between stash and restore
#      (left in place if <home>/logs already exists).
#    - a stray sespy/logs in the NEW layout (sespy_app/__init__.py exists and
#      sespy/ has no modules/): an old-code worker that outlived the cutover
#      (Shiny Server keeps existing sessions on the old process) recreated
#      it inside the library; it is moved aside, never deleted, and the
#      deploy continues.
#    - a half-done cutover (sespy_app/__init__.py installed, sespy/ still the
#      monolith with modules/): the cutover chain died after the sespy_app
#      pair, so sespy_app/logs holds the migrated store and a sespy/logs
#      beside it was recreated by the still-live monolith; it is moved aside
#      with a warning and the deploy finishes the cutover.
#    - sespy/logs AND sespy_app/logs both present in the genuine OLD layout
#      (no sespy_app/__init__.py, sespy/ the monolith): two feedback stores,
#      which only a human can merge; abort before any upload or swap.
#    - a half-uploaded app.py.incoming is removed.
#    - .feedback-store-handoff exists: a rollback swap (staged code without
#      the marker) died after moving $APP_DIR/logs into
#      sespy_app.incoming/logs and before the store reached its new package.
#      That logs/ is the ORIGINAL store: it goes back to $APP_DIR/logs (the
#      installed code is still the marker code), and a store a worker created
#      at sespy_app/logs meanwhile is set aside, as undo_swap does when it
#      can. The record is then removed.
#    - the store would migrate to $APP_DIR/logs (see the header) but an
#      $APP_DIR/logs without feedback.db is in the way, or a store sits at
#      $APP_DIR/logs in the genuine old layout (monolith sespy/, no
#      sespy_app/__init__.py: a stray after a monolith rollback): abort
#      (exit 5) before any upload, naming it; never overwrite or merge. In a
#      half-done cutover (sespy_app/__init__.py installed) $APP_DIR/logs is
#      the live store and the deploy proceeds; the monolith's sespy/logs goes
#      aside after the swap.
#    - $APP_DIR/sespy_app.retired exists: a monolith rollback
#      (deploy/rollback_to_monolith.sh) was interrupted after retiring
#      sespy_app/, so the live feedback store may sit in .retired/logs. This
#      script would start an empty store beside it; abort before anything
#      else in the prologue, and again first thing in the swap.
# Remote helpers, defined in every ssh that may delete a .old/.incoming dir.
# aside_logs DIR WHY: move DIR/logs to a fresh logs.rescued-<ts>[-DIR-n].
# rescue_logs DIR HOME: move DIR/logs to HOME/logs, or aside if that exists.
REMOTE_RESCUE='aside_logs() {
  base="logs.rescued-$(date +%Y%m%d%H%M%S)"
  r="$base"
  n=0
  while [ -e "$r" ]; do n=$((n + 1)); r="$base-$1-$n"; done
  mv -T "$1/logs" "$r" &&
    echo "!! WARNING: $1/logs $2; kept it as $PWD/$r - merge it by hand" >&2
}
rescue_logs() {
  [ -e "$1/logs" ] || return 0
  if [ ! -e "$2/logs" ]; then
    mkdir -p "$2" && mv -T "$1/logs" "$2/logs"
  else
    aside_logs "$1" "was stranded and $2/logs already exists"
  fi
}'
# Prologue-only helpers. needs_restore X: X.old is a dir and X is absent or
# not a package. check_restore X: fail (4), naming X, when a non-package X in
# the way holds more than logs/. restore_old X: set X/logs aside, rmdir X (it
# is empty then; never rm -rf), and rename X.old back to X.
REMOTE_RESTORE='needs_restore() { [ -d "$1.old" ] && [ ! -e "$1/__init__.py" ]; }
check_restore() {
  needs_restore "$1" || return 0
  [ -e "$1" ] || return 0
  if [ -n "$(ls -A "$1" | grep -vx logs)" ]; then
    echo "!! $PWD/$1 is not a package (no __init__.py) and holds more than logs/, so $1.old cannot be restored over it; move it away by hand" >&2
    return 4
  fi
}
restore_old() {
  needs_restore "$1" || return 0
  if [ -e "$1" ]; then
    if [ -e "$1/logs" ]; then
      aside_logs "$1" "was recreated in a non-package $1/ beside $1.old" || return
    fi
    rmdir "$1" || return
  fi
  mv -T "$1.old" "$1"
}'
# NEW_LAYOUT: remote test, true once sespy_app/ is installed and sespy/ is
# the library (no monolith modules/).
NEW_LAYOUT='[ -e sespy_app/__init__.py ] && [ ! -e sespy/modules ]'
STRAY_WHY='was recreated by a pre-cutover worker'
# Half-done cutover: sespy_app/__init__.py installed but sespy/ still the
# monolith (modules/). Tested as [ -e sespy_app/__init__.py ] in the branch
# where NEW_LAYOUT is false, i.e. where sespy/modules exists.
HALF_WHY='was recreated by the monolith after a half-done cutover'
TWO_STORES="two feedback stores: merge $APP_DIR/sespy/logs and $APP_DIR/sespy_app/logs by hand (after a monolith rollback, a bare sespy_app/logs is a stray: rerun deploy/rollback_to_monolith.sh --run to set it aside, see deploy/ROLLBACK.md section B step 5)"
RETIRED="a monolith rollback was interrupted ($APP_DIR/sespy_app.retired exists and may hold the live feedback store); finish it with deploy/rollback_to_monolith.sh --run (see deploy/ROLLBACK.md) before deploying"
# Store home (#36). INSTALLED_MARKED: remote test, true when the live
# sespy_app/feedback_store.py carries the marker. WOULD_MIGRATE: the swap is
# to move sespy_app/logs to $APP_DIR/logs (not migrated yet, a store in the
# package, the marker in both the installed and the staged code).
# INSTALLED_AGED: the installed copy is old enough that pre-marker sessions
# have drained. STORE_HERE: logs/feedback.db is the store (see the header).
# LOGS_STRAY: pre-marker code installed beside both stores sets logs/ aside.
INSTALLED_MARKED="grep -qsF '$STORE_MARKER' sespy_app/feedback_store.py"
INSTALLED_AGED='[ -n "$(find sespy_app/feedback_store.py -mmin +'"$MIGRATE_MIN_AGE"' 2>/dev/null)" ]'
WOULD_MIGRATE="[ ! -f logs/feedback.db ] && [ $STAGED_MARKER = 1 ] && [ -f sespy_app/logs/feedback.db ] && $INSTALLED_MARKED && $INSTALLED_AGED"
STORE_HERE="{ [ -f logs/feedback.db ] && { $INSTALLED_MARKED || [ ! -e sespy_app/logs ]; }; }"
LOGS_STRAY="if [ -f logs/feedback.db ] && [ -e sespy_app/logs ] && ! $INSTALLED_MARKED; then aside_logs . 'is not the store: the installed code reads only sespy_app/logs'; fi"
DEFER_NOTE="==> feedback store stays in the package this time; it moves to $APP_DIR/logs on a deploy at least $MIGRATE_MIN_AGE min after this one (with no deploy in between). Set DEPLOY_STORE_MIGRATE_MIN_AGE_MIN lower to force it once old sessions have ended (razinkele/SESPy#36)"
APP_LOGS_UNKNOWN="$APP_DIR/logs exists but holds no feedback.db, so the feedback store cannot move there from sespy_app/logs (razinkele/SESPy#36); it is not the store: move it away by hand, then rerun"
APP_LOGS_MONOLITH="$APP_DIR/logs/feedback.db exists beside the monolith sespy/ (sespy/modules, no sespy_app/ installed), whose store is sespy/logs, so it is a stray from a split-layout worker that outlived a monolith rollback: rerun deploy/rollback_to_monolith.sh --run to set it aside (see deploy/ROLLBACK.md section B step 5), then rerun"
STORE_CHECK="if [ -f logs/feedback.db ] && [ -e sespy/modules ] && [ ! -e sespy_app/__init__.py ] && [ ! -e sespy_app.old/__init__.py ]; then echo '!! $APP_LOGS_MONOLITH' >&2; exit 5; fi &&
  if [ -e logs ] && $WOULD_MIGRATE; then echo '!! $APP_LOGS_UNKNOWN' >&2; exit 5; fi"
prologue_rc=0
ssh "$SERVER" "$REMOTE_RESCUE
$REMOTE_RESTORE
  mkdir -p '$APP_DIR' &&
  cd '$APP_DIR' &&
  if [ -e sespy_app.retired ]; then exit 6; fi &&
  $STORE_CHECK &&
  check_restore sespy_app &&
  check_restore sespy &&
  restore_old sespy_app &&
  restore_old sespy &&
  if [ -e .feedback-store-handoff ]; then
    if [ -e sespy_app.incoming/logs ] && $INSTALLED_MARKED; then
      if [ -e sespy_app/logs ]; then aside_logs sespy_app 'was created by a worker while the store sat in sespy_app.incoming'; fi &&
      if [ -e logs ]; then aside_logs . 'appeared while the store sat in sespy_app.incoming'; fi &&
      mv -T sespy_app.incoming/logs logs;
    fi &&
    rm -f .feedback-store-handoff;
  fi &&
  $LOGS_STRAY &&
  if $STORE_HERE; then home=.; elif [ -d sespy_app ]; then home=sespy_app; else home=sespy; fi &&
  rescue_logs sespy_app.old \"\$home\" &&
  rescue_logs sespy_app.incoming \"\$home\" &&
  rescue_logs sespy.old \"\$home\" &&
  rescue_logs sespy.incoming \"\$home\" &&
  if [ ! -e \"\$home/logs\" ] && [ -d .deploy-keep/logs ]; then
    mkdir -p \"\$home\" && mv -T .deploy-keep/logs \"\$home/logs\";
  fi &&
  if [ -d .deploy-keep ] && [ ! -e .deploy-keep/logs ]; then rm -rf .deploy-keep; fi &&
  rm -rf sespy_app.old sespy_app.incoming sespy.old sespy.incoming &&
  rm -f app.py.incoming &&
  if $NEW_LAYOUT; then
    if [ -e sespy/logs ]; then aside_logs sespy '$STRAY_WHY'; fi;
  elif [ -e sespy/logs ] && [ -e sespy_app/logs ]; then
    if [ -e sespy_app/__init__.py ]; then aside_logs sespy '$HALF_WHY'; else exit 3; fi;
  fi
" || prologue_rc=$?
if [ "$prologue_rc" -eq 3 ]; then
  echo "!! ${TWO_STORES}. Aborting before upload; nothing was swapped." >&2
  exit 2
elif [ "$prologue_rc" -eq 6 ]; then
  echo "!! ${RETIRED}. Aborting before upload; nothing was changed." >&2
  exit 2
elif [ "$prologue_rc" -eq 5 ]; then
  echo "!! the feedback store home on ${SERVER} needs a human (named above). Aborting before upload; nothing was changed." >&2
  exit 2
elif [ "$prologue_rc" -eq 4 ]; then
  echo "!! a non-package directory blocks restoring its .old on ${SERVER} (named above). Aborting before upload; nothing was swapped." >&2
  exit 2
elif [ "$prologue_rc" -ne 0 ]; then
  echo "!! the recovery step on ${SERVER} failed (exit $prologue_rc). Aborting before upload." >&2
  exit "$prologue_rc"
fi

# 4. Upload both packages and app.py beside the live ones, ALL before any
#    rename, then swap in ONE remote && chain:
#    - a stray sespy/logs in the new layout or in a half-done cutover goes
#      aside (as in step 3; a worker may have recreated it since), while two
#      stores in the genuine old layout abort before any rename;
#    - the feedback store (#36), checked again as in step 3 (exit 5):
#      * not yet migrated, marker installed (for at least
#        DEPLOY_STORE_MIGRATE_MIN_AGE_MIN minutes) and staged: sespy_app/logs
#        moves ONCE to $APP_DIR/logs (mv -T, never over anything), before
#        any rename, and is then treated as migrated;
#      * a logs/feedback.db beside sespy_app/logs while pre-marker code is
#        installed is not the store (that code cannot read it): set aside;
#      * migrated ($APP_DIR/logs/feedback.db exists): no store move at all, so
#        no worker can lose a write to the swap; a sespy_app/logs present now
#        is a stray, set aside. Only when the staged code lacks the marker (a
#        rollback to a pre-#36 tag) does $APP_DIR/logs move into
#        sespy_app.incoming/logs, and an $APP_DIR/logs a worker recreates
#        meanwhile is set aside after the swap;
#      * otherwise, as before: the store moves into sespy_app.incoming as a
#        whole logs/ dir: sespy_app/logs on repeat deploys, or, once, the
#        pre-split sespy/logs;
#    - the sespy_app rename pair, then the sespy rename pair. sespy_app goes
#      first: at the cutover MosaicSES then resolves sespy_app against the
#      still-old sespy/ (compatible: 1.17.1 is a superset of the 1.18.0
#      library API); on later releases the two packages differ for at most
#      the length of this one command;
#    - app.py.incoming renamed over app.py right after both pairs, so a
#      process spawned after the chain never pairs the old app.py with the
#      new packages (at the cutover the old app.py imports sespy.modules,
#      which the library does not have);
#    - logs a worker recreated meanwhile in sespy_app.old or sespy.old are
#      rescued before those dirs are deleted, and a sespy/logs that an
#      old-code worker recreated inside the new library is moved aside.
#    mv -T fails (instead of nesting the package) if a worker recreated a
#    package dir in the instant between a pair's two renames.
#    A failure from the logs move up to app.py (swap_pairs) undoes the swap
#    there and then (undo_swap, razinkele/SESPy#37): BOTH pairs go back, not
#    just the failed one, because app.py is still the old one and the new
#    sespy_app may need the new library; the feedback store returns to its
#    home and a worker's recreated store is set aside, as in step 3 (a
#    migrated store that the swap did not move is left untouched). The
#    .incoming dirs stay for the next run's step 3 to clear. Only if the
#    undo itself fails is the repair left to that rerun.
scp -rq "$STAGE/sespy_app" "$SERVER:$APP_DIR/sespy_app.incoming"
scp -rq "$STAGE/sespy" "$SERVER:$APP_DIR/sespy.incoming"
scp -q "$STAGE/app.py" "$SERVER:$APP_DIR/app.py.incoming"
swap_rc=0
ssh "$SERVER" "$REMOTE_RESCUE
$REMOTE_RESTORE
app_swapped=0
lib_swapped=0
mig=0
store_moved=0
swap_pairs() {
  if [ \"\$mig\" = 1 ]; then
    if [ $STAGED_MARKER = 0 ]; then
      : > .feedback-store-handoff && mv -T logs sespy_app.incoming/logs && store_moved=1;
    fi;
  elif [ -d sespy_app/logs ]; then mv -T sespy_app/logs sespy_app.incoming/logs && store_moved=1;
  elif [ -d sespy/logs ]; then mv -T sespy/logs sespy_app.incoming/logs && store_moved=1; fi &&
  if [ -e sespy_app ]; then mv -T sespy_app sespy_app.old; fi &&
  mv -T sespy_app.incoming sespy_app &&
  app_swapped=1 &&
  if [ -e sespy ]; then mv -T sespy sespy.old; fi &&
  mv -T sespy.incoming sespy &&
  lib_swapped=1 &&
  mv -f app.py.incoming app.py
}
undo_swap() {
  if [ \"\$lib_swapped\" = 1 ]; then mv -T sespy sespy.incoming || return; fi
  if [ \"\$app_swapped\" = 1 ]; then mv -T sespy_app sespy_app.incoming || return; fi
  check_restore sespy_app && check_restore sespy &&
  restore_old sespy_app && restore_old sespy &&
  if [ \"\$mig\" = 1 ]; then home=.; elif [ -d sespy_app ]; then home=sespy_app; else home=sespy; fi &&
  # The original store is in sespy_app.incoming/logs once the logs move ran;
  # a store at home now was recreated by a worker meanwhile (possibly
  # carried back in by restore_old), so it goes aside and the original
  # returns. Exit 10, not 9, if the original cannot be put back. A migrated
  # store the swap did not move stays where it is; any logs/ in
  # sespy_app.incoming is then a stray.
  if [ \"\$mig\" = 1 ] && [ \"\$store_moved\" != 1 ]; then
    rescue_logs sespy_app.incoming . || return;
  elif [ -e sespy_app.incoming/logs ]; then
    if [ -e \"\$home/logs\" ]; then
      aside_logs \"\$home\" 'was recreated by a worker during the swap' || return;
    fi;
    mkdir -p \"\$home\" && mv -T sespy_app.incoming/logs \"\$home/logs\" || return;
  fi &&
  rescue_logs sespy.incoming \"\$home\" &&
  rescue_logs sespy_app.old \"\$home\" &&
  rescue_logs sespy.old \"\$home\" &&
  if [ \"\$mig\" = 1 ] && [ -e sespy_app/logs ]; then
    aside_logs sespy_app 'was recreated by a worker during the swap, beside the store in $APP_DIR/logs' || return;
  fi &&
  rm -f .feedback-store-handoff
}
  cd '$APP_DIR' &&
  if [ -e sespy_app.retired ]; then echo '!! $RETIRED' >&2; exit 6; fi &&
  if $NEW_LAYOUT; then
    if [ -e sespy/logs ]; then aside_logs sespy '$STRAY_WHY'; fi;
  elif [ -e sespy/logs ] && [ -e sespy_app/logs ]; then
    if [ -e sespy_app/__init__.py ]; then aside_logs sespy '$HALF_WHY';
    else echo '!! $TWO_STORES' >&2; exit 3; fi;
  fi &&
  $STORE_CHECK &&
  $LOGS_STRAY &&
  if $WOULD_MIGRATE; then
    mv -T sespy_app/logs logs &&
      echo '==> feedback store moved from sespy_app/logs to $APP_DIR/logs (razinkele/SESPy#36)';
  elif [ ! -f logs/feedback.db ] && [ $STAGED_MARKER = 1 ] && [ -e sespy_app/logs ]; then
    echo '$DEFER_NOTE';
  fi &&
  if $STORE_HERE; then mig=1; fi &&
  if [ \"\$mig\" = 1 ] && [ -e sespy_app/logs ]; then
    aside_logs sespy_app 'is a stray beside the store in $APP_DIR/logs (a worker running pre-marker code)';
  fi &&
  if ! swap_pairs; then
    if undo_swap; then exit 9; else exit 10; fi;
  fi &&
  if [ \"\$mig\" = 1 ] && [ $STAGED_MARKER = 1 ]; then post=.; else post=sespy_app; fi &&
  rescue_logs sespy_app.old \"\$post\" &&
  rescue_logs sespy.old \"\$post\" &&
  if [ \"\$post\" = . ] && [ -e sespy_app/logs ]; then
    aside_logs sespy_app 'was recreated by a worker running pre-marker code, beside the store in $APP_DIR/logs';
  fi &&
  if [ \"\$store_moved\" = 1 ] && [ \"\$mig\" = 1 ] && [ -e logs ]; then
    aside_logs . 'was recreated by a worker after the store moved back into sespy_app/';
  fi &&
  if [ -e sespy/logs ]; then aside_logs sespy 'was recreated by a worker still running the old code'; fi &&
  rm -f .feedback-store-handoff &&
  rm -rf sespy_app.old sespy.old &&
  rm -rf '$APP_DIR/__pycache__' '$APP_DIR/docs/screenshots'
" || swap_rc=$?
if [ "$swap_rc" -eq 5 ]; then
  echo "!! the feedback store home on ${SERVER} needs a human (named above). Nothing was swapped; the uploaded .incoming copies are cleared by the next run." >&2
  exit 2
elif [ "$swap_rc" -eq 9 ]; then
  echo "!! the swap on ${SERVER} failed and was undone: the previous release was restored (both packages, app.py untouched, feedback store back in place; any store set aside is named above). Nothing was reloaded. Rerun deploy/deploy.sh once the cause is fixed." >&2
  exit "$swap_rc"
elif [ "$swap_rc" -eq 10 ]; then
  echo "!! the swap on ${SERVER} failed and undoing it failed too (see above); restart.txt was not touched. Rerun deploy/deploy.sh: its step 3 repairs a half-done swap." >&2
  exit "$swap_rc"
elif [ "$swap_rc" -ne 0 ]; then
  echo "!! the swap on ${SERVER} failed (exit $swap_rc); the settings file and restart.txt were not touched (app.py is renamed only after both package pairs). Rerun deploy/deploy.sh: its step 3 repairs a half-done swap." >&2
  exit "$swap_rc"
fi

# 5. The other runtime items (stale top-level bytecode and screenshots were
#    cleared above, since scp overwrites but never deletes); app.py went in
#    with the swap.
OTHERS=()
for p in "$STAGE"/*; do
  case "$(basename "$p")" in
    sespy | sespy_app | app.py) ;;
    *) OTHERS+=("$p") ;;
  esac
done
if [ "${#OTHERS[@]}" -gt 0 ]; then
  scp -rq "${OTHERS[@]}" "$SERVER:$APP_DIR/"
fi

# 6. Create the server settings file if absent (an existing one keeps its
#    content), chmod 0644 either way so user shiny can read what the
#    pre-flight read; then reload: Shiny Server restarts an app's workers when
#    restart.txt changes. A settings failure only warns: it must not skip the
#    reload of the code that is already swapped in.
ssh "$SERVER" "
  if [ ! -e '$SETTINGS' ]; then
    ( umask 022 && printf 'SESPY_R_DATA_DIR=%s\n' '$DEFAULT_R_DATA_DIR' > '$SETTINGS' ) ||
      echo '!! WARNING: could not create $SETTINGS' >&2
  fi
  if [ -e '$SETTINGS' ]; then
    chmod 0644 '$SETTINGS' || echo '!! WARNING: could not chmod 0644 $SETTINGS' >&2
  fi
  touch '$APP_DIR/restart.txt'
"
echo "==> Done. ${APP_DIR} updated to ${VERSION}; Shiny Server reloads on next request."

# 7. MosaicSES symlinks this sespy/ and sespy_app/; restart it too. The SESPy deploy has
#    already succeeded, so a failure here only warns.
if [ -n "${DEPLOY_MOSAIC_DIR:-}" ]; then
  if ssh "$SERVER" "touch '$DEPLOY_MOSAIC_DIR/restart.txt'"; then
    echo "==> MosaicSES at ${DEPLOY_MOSAIC_DIR} restarted; run its deploy/verify_live.py."
  else
    echo "!! WARNING: could not touch ${DEPLOY_MOSAIC_DIR}/restart.txt; restart MosaicSES by hand." >&2
  fi
fi
exit 0

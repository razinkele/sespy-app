# Rolling back the SESPy app

Two kinds of rollback exist. Pick the one that matches where you are going.
The design is in spec section 9 ("Deploy and cutover", Rollback) of
`docs/superpowers/specs/2026-11-19-library-app-split-design.md`.

All commands are single lines. Run them from the sespy-app checkout unless
the step says otherwise.

## Where the feedback store lives

The feedback store is a `logs/` directory (`feedback.db` plus its
`feedback.db-wal` / `feedback.db-shm` sidecars). Since razinkele/SESPy#36 its
home is `<app dir>/logs`, outside the `sespy_app/` package that a deploy
swaps. Older releases keep it in `<app dir>/sespy_app/logs`, and the
pre-split monolith in `<app dir>/sespy/logs`.

`deploy/deploy.sh` moves the store to `<app dir>/logs` late on purpose: only
when the code already running on the server knows that path (its
`sespy_app/feedback_store.py` has the line `# feedback-store-home: app-dir`)
AND the previous deploy was at least 24 hours ago
(`DEPLOY_STORE_MIGRATE_MIN_AGE_MIN`, default 1440 minutes). Every deploy
re-uploads that file, so the wait counts from the LAST deploy, with no deploy
in between; that is at least as long as the line has been live, so sessions
still running older code, which only know `sespy_app/logs`, have ended. So
the first deploy of a release with that line keeps the store in
`sespy_app/logs`, and so does any deploy less than 24 hours after the
previous one (the deploy prints a note); the first deploy at least 24 hours
after the previous one moves it. To force the move sooner, once sessions
started before the marker release have ended, run the deploy with
`DEPLOY_STORE_MIGRATE_MIN_AGE_MIN` set lower (for example `0`).

Known residual: a worker that picked the package path just before the deploy
moves `sespy_app/logs` to `<app dir>/logs` can still write one row into a
recreated `sespy_app/logs`. That row is not lost: the next deploy sets that
directory aside as `logs.rescued-<timestamp>` for a manual merge.

`SESPY_FEEDBACK_DB`: if the workers' environment sets it, the app uses that
path for every save and ignores both default paths, so the site manages that
store itself. The deploy and rollback scripts cannot see the workers'
environment and only move the default store. Keep such a path outside
`sespy_app/` (a path inside it is swapped away with the package) and outside
`<app dir>/logs` (the scripts would treat a file there as the default store:
a rerun of `rollback_to_monolith.sh`, for example, adopts a
`logs/feedback.db` while `sespy_app.retired` exists). Not checked in code.

If a rollback swap dies after moving `<app dir>/logs` into
`sespy_app.incoming/logs`, it leaves the record `<app dir>/.feedback-store-handoff`.
The next run of `deploy/deploy.sh` (the same rollback command) puts the
original store back first, and sets aside any store a worker created at
`sespy_app/logs` meanwhile. Do not delete the record by hand.
A `logs/feedback.db` that turns up while older code (without the line) is
installed beside `sespy_app/logs` is not the store; the deploy sets it aside
as `logs.rescued-<timestamp>`. The app itself never creates
`<app dir>/logs`. To see where it is now: `ssh <server> ls -d <app dir>/logs/feedback.db <app dir>/sespy_app/logs/feedback.db`

## A. Back to an earlier sespy-app release (app to app)

Use this when production runs sespy-app and you want an older sespy-app tag.
It stays in the split layout. Use `deploy.sh --rollback` from the current
tree, pointed at a worktree of the older app tag and a library worktree at
the tag that older app pins:

1. `git worktree add /abs/path/sespy-app-rollback v1.0.0`
2. `git -C <SESPy repo> worktree add /abs/path/sespy-lib-rollback v1.18.0`
3. `DEPLOY_REPO_ROOT=/abs/path/sespy-app-rollback DEPLOY_LIBRARY_ROOT=/abs/path/sespy-lib-rollback bash deploy/deploy.sh --rollback`

Never run an older tree's own `deploy.sh` (for example
`/abs/path/sespy-app-rollback/deploy/deploy.sh`). Always run the CURRENT
script with `DEPLOY_REPO_ROOT`: an older script lacks the current safety
checks, and over an interrupted monolith rollback it can create the "exit 4"
state below.

The store and the rollback: when the older tag's
`sespy_app/feedback_store.py` lacks the `# feedback-store-home: app-dir`
line, it only knows `sespy_app/logs`. The current script then moves
`<app dir>/logs` into the new `sespy_app/logs` during the swap (and back to
`<app dir>/logs` if the swap fails and is undone). Nothing to do by hand.

If you must run an OLD tag's own `deploy.sh` anyway, it does not know
`<app dir>/logs` and would leave the store there, unread, while the old code
starts an empty one. First move the store back into the package by hand, on
the server in the app directory (`ssh <server>`, then `cd <app dir>`):
`[ -f logs/feedback.db ] && [ ! -e sespy_app/logs ] && mv -T logs sespy_app/logs`
It does nothing if there is no store at `logs/` or if `sespy_app/logs`
already exists (then compare the two as in "Exit 4" below before merging by
hand). The running code follows the move on its next request, so no
feedback is lost.

## B. Back to the pre-split monolith (SESPy v1.17.1)

Use this only to leave the split layout entirely.

**Valid only while MosaicSES 0.9.x is live.** The 0.9.x bridge works on both
layouts. After MosaicSES 0.10.0 is live, first roll MosaicSES back to 0.9.3
with its own release flow, and only then roll the app back with the steps
below.

1. Create a FRESH v1.17.1 worktree of the SESPy repo, with no
   `deploy/config.env`:
   `git -C <SESPy repo> worktree add --detach <path-to>/sespy-v1171-rb v1.17.1`
   Do not reuse `sespy-v1171`: it has its own `deploy/config.env`, which the
   v1.17.1 script reads after the env. That makes it a second source of server
   settings, and it re-sets `DEPLOY_MOSAIC_DIR`, so the v1.17.1 deploy would
   restart MosaicSES too early (see below). The script prints a WARNING if the
   tree you give it has a `deploy/config.env`.
   The rollback also finds a store at `<app dir>/logs` (see "Where the
   feedback store lives" above) and moves it to `sespy/logs`.
2. Check what will run (prints both steps; changes nothing):
   `MONOLITH_ROOT=<path-to>/sespy-v1171-rb bash deploy/rollback_to_monolith.sh`
3. Run it:
   `MONOLITH_ROOT=<path-to>/sespy-v1171-rb bash deploy/rollback_to_monolith.sh --run`
4. Verify MosaicSES from the MosaicSES checkout:
   `micromamba run -n shiny python deploy/verify_live.py`
5. Later, once sessions opened before the rollback have ended (and whenever
   MosaicSES `verify_live.py` fails), check that no `sespy_app/` came back:
   `ssh <server> ls -d <app dir>/sespy_app`
   It should say "No such file or directory". If `sespy_app/` is there, a
   worker that outlived the rollback recreated it (usually just
   `sespy_app/logs`). Rerun step 3: it sets that stray store aside as
   `logs.rescued-<timestamp>` and removes the empty directory, keeping the
   live `sespy/logs`.
   Check `<app dir>/logs` the same way (`ssh <server> ls -d <app dir>/logs`):
   a split-layout worker can recreate `logs/feedback.db` there too, and the
   rerun sets it aside the same way.

What step 3 does:

- **Step 1** runs `deploy/deploy.sh --rollback` from the v1.17.1 tree. It gets
  `DEPLOY_SERVER` and `DEPLOY_DIR` from this repo's `deploy/config.env`, and
  an EMPTY `DEPLOY_MOSAIC_DIR`, so it does not restart MosaicSES while
  `sespy_app/` still exists. (A `deploy/config.env` in the v1.17.1 tree could
  re-set it; that is why step 1 above asks for a fresh tree.)
- **Step 2** runs only if step 1 exits 0. It is one remote `&&` chain in the
  app directory:
  1. check that `sespy/modules` is present (the monolith is really deployed),
     and stop otherwise (exit 3). Also stop (exit 7) if `sespy_app.old/logs`
     or `sespy_app.incoming/logs` exists: see "Exit 7" below;
  2. rename `sespy_app` to `sespy_app.retired` before anything reads the
     store. Workers find the store by its path, so nothing can write into
     `.retired` after this, and the MosaicSES symlink dangles from here.
     If the store lives in `<app dir>/logs` (razinkele/SESPy#36), it is then
     moved into `sespy_app.retired/logs` (a `sespy_app.retired/logs` already
     there is a stray and is set aside first), so the next step handles it
     like a store from `sespy_app/logs`;
  3. if `sespy_app.retired/logs` exists (the live store): first set aside any
     `sespy/logs` the monolith already wrote, as `logs.rescued-<timestamp>`,
     then `mv -T sespy_app.retired/logs sespy/logs`. This set-aside happens
     only on this path, while the live store is still in `.retired`; on a
     rerun after the store has moved, `sespy/logs` is kept as it is;
  4. if a worker recreated `sespy_app/`, set its `logs/` aside as
     `logs.rescued-<timestamp>` and remove the empty directory with `rmdir`.
     It is never `rm -rf`'d: if it holds anything else, the chain stops and
     names it, for you to move by hand before rerunning. A
     `<app dir>/logs/feedback.db` that appears after the store moved is set
     aside the same way;
  5. delete `sespy_app.retired`, only once its `logs/` has moved out;
  6. touch `restart.txt` for the app and for MosaicSES (`DEPLOY_MOSAIC_DIR`).
     If `DEPLOY_MOSAIC_DIR` is empty, the script warns that MosaicSES will
     not be restarted; touch its `restart.txt` by hand.
- If the monolith deploy fails, the chain does not run.
- No feedback store is ever deleted, and a stray store never replaces the
  live `sespy/logs`. Rerunning step 3 is safe after a stop between any two
  steps: a `sespy_app.retired` still holding `logs/` is resumed, not deleted.
- If both an installed `sespy_app/` and a `sespy_app.retired/` exist, the
  chain stops without changing anything (exit 4): see "Exit 4" below.

### If it stops halfway

- **Stopped after the v1.17.1 deploy but before the chain:** the remote looks
  like a half-cutover, with the monolith `sespy/` beside the leftover
  `sespy_app/` that holds the live `sespy_app/logs`. Rerun step 3 to finish.
  (If the store had migrated, the live store is `<app dir>/logs` instead.)
  If instead a later sespy-app cutover deploy runs over that state, it sets
  the monolith's newer `sespy/logs` aside as `logs.rescued-<timestamp>` and
  keeps the live store (`sespy_app/logs`, or `<app dir>/logs` once
  migrated). Nothing is lost, but the rows in the rescued directory need a
  manual merge into the live store.
- **Stopped inside the chain, with `sespy_app.retired` left on the server:**
  rerun step 3. Until you do, `deploy/deploy.sh` refuses to deploy: it aborts
  before any upload, because the live store may still be in
  `sespy_app.retired/logs`.

### Exit 4: an installed `sespy_app/` beside `sespy_app.retired/`

The rollback stops (exit 4) and `deploy.sh` refuses too (exit 6). One of the
two directories holds the live feedback store and the other a stale one.
Running an older tree's own `deploy.sh` over an interrupted rollback can
create this state. Never `rm -rf` either directory.

If `<app dir>/logs/feedback.db` exists, the store may have migrated
(razinkele/SESPy#36). Do not pick a directory at random: the rerun adopts
`<app dir>/logs` only if the directory it retires has the marker line or
has no `logs/`.

1. Check the history first, as in steps 1 and 2 below, but include
   `logs/feedback.db`:
   `sqlite3 -readonly logs/feedback.db "select count(*), max(created_at) from feedback"`
2. Find which tree has the marker:
   `grep -l 'feedback-store-home: app-dir' sespy_app/feedback_store.py sespy_app.retired/feedback_store.py`
3. If `logs/feedback.db` holds the full history, KEEP the tree that has
   the marker and set the other one aside with step 3 or step 4 below. If
   neither tree has the marker, keep either one, but first set aside the
   `logs/` of the tree you keep:
   `mv -T <kept tree>/logs logs.rescued-$(date +%Y%m%d%H%M%S)`.
   Then rerun step 3 of section B. It moves `<app dir>/logs` to
   `sespy/logs`.
4. If one of the package `logs/` holds the full history instead, go on
   with the steps below. Set `<app dir>/logs` aside first:
   `mv -T logs logs.rescued-$(date +%Y%m%d%H%M%S)`

Run these on the server, in the app directory (`ssh <server>`, then
`cd <app dir>`). The first two only read.

1. Compare the modification times (include the `-wal` files):
   `ls -l --time-style=full-iso sespy_app/logs sespy_app.retired/logs`
2. Compare row counts and the newest row (needs the `sqlite3` tool; without it, go by step 1):
   `sqlite3 -readonly sespy_app/logs/feedback.db "select count(*), max(created_at) from feedback"`
   `sqlite3 -readonly sespy_app.retired/logs/feedback.db "select count(*), max(created_at) from feedback"`
   The live store is the one with the full history, usually `sespy_app.retired`.
3. If the installed `sespy_app/` is the stale one, set it aside:
   `mv -T sespy_app/logs logs.rescued-$(date +%Y%m%d%H%M%S)`
   `mv -T sespy_app sespy_app.stale-$(date +%Y%m%d%H%M%S)`
4. If `sespy_app.retired/` is the stale one, set it aside instead:
   `mv -T sespy_app.retired/logs logs.rescued-$(date +%Y%m%d%H%M%S)`
   `mv -T sespy_app.retired sespy_app.stale-$(date +%Y%m%d%H%M%S)`
5. Rerun step 3 of section B. It adopts the remaining live store.

Merge any rows in the `logs.rescued-*` directory into the live store by hand.
Keep the `sespy_app.stale-*` directory until you have checked it holds no
`logs/`.

### Exit 7: a store left by an interrupted sespy-app deploy

The monolith redeploy (step 1) already ran; the layout chain changed nothing.
It stopped because `sespy_app.incoming/logs` or `sespy_app.old/logs` holds a
feedback store that an interrupted sespy-app deploy left there.

The most likely case is cutover day. `deploy.sh` moves `sespy/logs` into
`sespy_app.incoming/logs`, then renames `sespy_app.incoming` to `sespy_app`.
If it died between those two steps, the live store is in
`sespy_app.incoming/logs`.

**Fix (primary):** hand the store to the rollback by moving it into
`sespy_app.retired/logs`, then rerun step 3 of section B. Run this on the
server, in the app directory (`ssh <server>`, then `cd <app dir>`). Only do
it if neither `sespy_app/__init__.py` nor `sespy_app.retired` exists. Paste
the line for the directory the message named:

- for `sespy_app.incoming` (cutover day):
  `[ -d sespy_app.incoming/logs ] && mkdir sespy_app.retired && { mv -T sespy_app.incoming/logs sespy_app.retired/logs || rmdir sespy_app.retired; }`
- for `sespy_app.old`:
  `[ -d sespy_app.old/logs ] && mkdir sespy_app.retired && { mv -T sespy_app.old/logs sespy_app.retired/logs || rmdir sespy_app.retired; }`

Each line does nothing if its directory holds no `logs/`. It never leaves an
empty `sespy_app.retired` behind.

If BOTH `.incoming/logs` and `.old/logs` exist, the deploy moved the live
store into `.incoming`, and a worker recreated the one in `.old`. Set the
`.old` one aside first, then use the `.incoming` line:
`mv -T sespy_app.old/logs logs.rescued-$(date +%Y%m%d%H%M%S)`
Rerun step 3 until it no longer stops at exit 7.

After the fix, an emptied `sespy_app.incoming/` or `sespy_app.old/` stays on
the server. That is expected and harmless. The next `deploy/deploy.sh` cleans
it up: its first step removes `.incoming`, and restores `.old`, which the swap
then replaces. If you stay on the monolith and want it gone sooner, check
that `ls -A <dir>` shows no `logs`, then rename it aside:
`mv -T <dir> sespy_app.stale-$(date +%Y%m%d%H%M%S)`

**Alternative (not a rollback):** `bash deploy/deploy.sh` from this checkout
also repairs the leftovers. But this COMPLETES the cutover instead of rolling
back: it deploys the split app again, and sets the monolith's newer
`sespy/logs` aside. Then rerun the rollback if you still want the monolith.

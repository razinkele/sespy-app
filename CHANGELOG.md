# Changelog

All notable changes to the SESPy app.

From 1.0.0 this is the sespy-app changelog; earlier entries are SESPy's (the app was split out of razinkele/SESPy at v1.17.1).

## [Unreleased]

### Fixed
- **Feedback sent while a deploy swaps the app is no longer lost** (razinkele/SESPy#36). The feedback store used to live inside the `sespy_app/` package, which a deploy moves aside and replaces; a feedback submitted in that moment recreated an empty store at the old path, and its rows ended up set aside as `logs.rescued-*` instead of in the live store. The store now lives in the app directory (`<app dir>/logs/feedback.db`), outside the package, and the deploy no longer moves it. The app picks the store on every save, so running sessions follow it. The move is late on purpose: the first deploy of this release keeps the store where it is (sessions still running the previous release only know the old path), and so does any deploy less than 24 hours after the previous deploy; the first deploy at least 24 hours after the previous one moves it. The wait counts from the last deploy, because every deploy re-uploads the code; it is `DEPLOY_STORE_MIGRATE_MIN_AGE_MIN` minutes (default 1440), and can be set lower to force the move once old sessions have ended. So the window closes from the **second** deploy that runs this code (and comes at least 24 hours after the deploy before it) onward, not with the first. The app never creates the store in the app directory itself; only the deploy puts it there. In a development checkout nothing changes.
- **The Power-Interest Grid draws each stakeholder in the right quadrant.** A stakeholder rated Medium counts as high, but its point could be drawn on the low side of the dividing line, in a different quadrant from the one the summary lists. Medium points are now drawn just inside the high side. The PNG download, drawn by the `sespy` library, has the same fix (razinkele/SESPy#57).
- **The Boolean panel no longer calls a connected diagram "disconnected"** because it has two or more drivers. The stability class now counts the separate parts of the diagram with link directions ignored, as the R app does. The algebraic connectivity beside it is unchanged and can still be zero for a connected diagram; the manual explains the difference.
- **Loop ids stay the same from one run to the next**, in the Loop Analysis panel and the reports, so `L001` names the same loop after a restart. The order differs from earlier reports. Diagrams that reach the loop limit can still vary.
- **Word report:** characters that Word files cannot hold (for example a vertical tab pasted from Excel) no longer stop the export.
- **Excel import: a confidence that is not a number** (e.g. "high") is reported in the import preview with its row, instead of raising an error. The workbook imports once the cell is corrected or left blank.
- **A confidence that cannot be used no longer breaks two analyses**, when a project file holds one: Behaviour Over Time (text, infinity or a number above 6) and the propagation uncertainty check (infinity).

### Changed
- **Library pinned to `sespy` 1.24.2** (from 1.23.1, so it includes 1.24.0 and 1.24.1). Excel import now reads an optional `Biomass` column on the Elements sheet, and the report's Food web section, which appears once feeding links are marked, adds Biomass, Share and KS (keystoneness) columns for members with a biomass. The app has no control for biomass yet and does not list the cells it could not read.
- **Leverage uncertainty intervals change for some diagrams**, mostly those without feedback, where one part of the score cannot be computed: the interval now measures the same thing as the score.
- **Shiny 1.10 or later is required** (was 1.7), in `pyproject.toml` and `environment.yml`. An environment that holds an older Shiny gets it upgraded at the next install.
- **Deploy and rollback scripts know the new store home.** `deploy/deploy.sh` moves the store to `<app dir>/logs` once, as above; a rollback with `deploy.sh --rollback` to an older release moves it back into `sespy_app/logs`, and `deploy/rollback_to_monolith.sh` moves it to the monolith's `sespy/logs`. A stray store a long-lived old session writes at a former path is set aside as `logs.rescued-*`, never deleted. If an unrelated `<app dir>/logs` without `feedback.db` is in the way, the deploy stops before changing anything. See `deploy/ROLLBACK.md` (including a manual step for anyone running an older tag's own `deploy.sh`).

## [1.4.2] — 2026-12-03

Library update to `sespy` 1.23.1.

### Fixed
- **Excel column names now match in any case**, as the Import Data help and the manual already said. Before, only sheet names were matched that way: a Connections sheet with `SOURCE`, `MAGNITUDE` or `DELAY`, or an Elements sheet with `ID` or `LABEL`, had those columns ignored without a warning. The magnitude headers listed for 1.4.1 are now accepted in any case too. A column spelled exactly as listed is still preferred over one that matches only when case is ignored, so workbooks that imported correctly before give the same result.
- **A magnitude column mixing TRUE/FALSE with numbers** is reported as an error on every server; with some pandas versions a TRUE could slip through as a weight of 1.

### Changed
- **Library pinned to `sespy` 1.23.1.**

## [1.4.1] — 2026-12-03

Library update to `sespy` 1.23.0.

### Changed
- **Library pinned to `sespy` 1.23.0.** Excel import reads an optional magnitude column (headers `magnitude`, `Magnitude`, `numeric_weight` or `Numeric weight`) into a numeric weight on each connection. The app has no control for weights yet; an imported weight is kept when you edit the connection. A model with any weight is saved in a newer format (schema 11) that older SESPy versions warn about; models without weights are saved as before.

## [1.4.0] — 2026-12-02

A Food Web panel: trophic levels and keystone species.

### Added
- **Food Web panel** (Analyze group). Tick the MPF elements that belong to the food web, mark who eats whom on the links between them (or accept the suggestions the panel makes from opposite two-way links), and read each species' trophic level, role, Jordán keystone index (K), topological importance, impact (how many other members a change reaches) and negative share. A chart places the species by level, and "Download CSV" saves the table. A species that has predators but no prey marked is flagged "Basal (no prey marked)" so you can check it really is a producer.
- **Food web section in the exported report** (HTML, PDF and Word) when feeding links are marked, from `sespy` 1.22.0.
- User manual section 21, Food Web; the following sections are renumbered.

### Changed
- **Library pinned to `sespy` 1.22.0.**
- A model with any food-web mark (a ticked member or a feeding link) is saved in a newer format that older SESPy versions warn about when they open it. Models without marks are saved as before. To remove every mark, untick all members and set every feeding link to "—" (marks on an unticked member's links are kept: tick it again, set its links to "—", then Clear).

### Known limitations
- The Food Web results table cannot be sorted in this version; sort the CSV instead.
- On a large web (about 60 members) the results take about 1.5 seconds to recompute after each edit.

## [1.3.3] — 2026-12-02

Bug fixes, a library patch (`sespy` 1.21.1) and safer deploys.

### Changed
- **Library pinned to `sespy` 1.21.1**, whose connection scorer no longer lets its per-name caches grow without limit in a long-running server (razinkele/SESPy#40). Scores are unchanged.

### Fixed
- **SES Wizard: Remove now works on a free-text step that already has saved answers** (razinkele/SESPy#38). Going back to a completed step and pressing Remove used to do nothing, and Next saved every answer again. Remove now drops the last row even if it was saved, and Next saves only the rows shown. In the R app, too, clicking a saved answer removes it.
- **Export Report: the "Include Regional Context" checkbox is shown in the session's language** (razinkele/SESPy#34). It used to keep the language the server started in, for example English in a `?lang=es` session, and it did not change when you switched language.

### Fixed (deploy)
- **A swap that fails halfway is now undone on the spot** (razinkele/SESPy#37). If a package rename fails mid-swap (for example because a worker recreated `sespy/logs` in between), `deploy.sh` puts both packages back, returns the feedback store to its place and keeps any store a worker recreated as `logs.rescued-*`. The previous release keeps running instead of a package being missing until the deploy is rerun. Exit 9 means "restored"; exit 10 means the undo failed too, and a rerun's recovery step repairs it as before.
- **The live-data pre-flight no longer trusts symlinks** (razinkele/SESPy#35). Permissions are read with `stat -L`, and a live file or parent directory that is a symlink stops the deploy before upload, unless `DEPLOY_SUDO_TEST=1` does a real read as user `shiny`. `--rollback` only warns, and `SESPY_SKIP_LIVE_CHECK` still skips the whole check.

## [1.3.2] — 2026-12-02

Small fixes to the propagation panel. No library change (still `sespy` 1.21.0).

### Fixed
- **Choosing a propagation preset no longer flashes "Settings: Custom"** for a moment while the Advanced sliders move to the preset's values. The note now waits a second for the sliders before saying the settings differ from the preset.

### Changed
- The app now logs, at debug level, when it drops a propagation or uncertainty result that a newer setting made stale. The tests use this to confirm the drop instead of waiting a fixed time.

## [1.3.1] — 2026-12-01

Follow-ups to signed propagation, from a code review. No library change (still `sespy` 1.21.0).

### Changed
- **The propagation table and bar chart name each element as "id · label"** (for example "A001 · Recreational boating"), as the pickers do, so two elements that share a label can be told apart. The CSV already has separate `id` and `label` columns and is unchanged in that respect.
- **The reading notes for signed propagation** now say that the fixed random seed makes a run reproducible, but the numbers are still estimates from random walks, so small differences between elements can be sampling noise (which is why the Sign column rules "~" within noise).

### Fixed
- **CSV downloads end records with CRLF** (the RFC 4180 default) in both the propagation and the causal paths exports, so a label containing a line break is always quoted and a spreadsheet reads it back as one cell.

### Internal
- The test for dropping a stale uncertainty result now holds the old worker until a replacement run has finished, so it fails if the generation guard is removed.
- The docs screenshot script skips the Intervention shot instead of saving an ablated result when the removal is not cleared.
- `tests/test_shell_e2e.py` no longer writes to a path on another laptop.

## [1.3.0] — 2026-12-01

Signed propagation. Requires the `sespy` library 1.21.0 (the pin moves from v1.20.0 to v1.21.0).

### Changed
- **Signed propagation replaces token diffusion in the Intervention panel.** Influence injected at the chosen element follows outgoing links (more often the stronger ones), flips sign on a negative link and loses part of its weight at every step. Removals set under "Remove these nodes" still apply, as they have since 1.0.0: a removed element is never reached. The library keeps `token_diffusion` for scripts.
- **Presets.** "Settings" offers "Interactive (1,000 tokens)" (the default), "Report (10,000 tokens)" and "Equal links, no decay (Donlan et al. 2026)". "Advanced settings" (collapsed) holds "Steps", "Decay per step", "Stop chance per step" and "Link choice"; editing them shows "Settings: Custom".
- **Result table.** Elements are listed with "Reach", "Median first step", "+ share", "− share", "Net mass" and "Sign" ("~" when the sign is within noise), plus a bar chart of reach split into positive and negative parts. A mass line accounts for all injected weight: decayed, stopped, absorbed at dead ends and still moving.

### Added
- **"Estimate uncertainty"** runs in the background over 200 perturbed versions of the network and adds "Reached in % of variants" and "Sign holds in %". It uses at most 1,000 tokens per version, so under the Report preset it is measured against its own 1,000-token run, and a caption says so.
- **"Download propagation (CSV)"** saves the parameters and the unrounded columns, with the uncertainty columns once computed. Text cells get the same formula guard as the paths CSV.
- **Speed.** On the 121-element, 386-link test model (source N080), on the DELL laptop: default 0.004 s, report 0.011 s, uncertainty 0.515 s.

## [1.2.0] — 2026-11-23

Causal path diagnostics. Requires the `sespy` library 1.20.0 (the pin moves from v1.19.0 to v1.20.0).

### Added
- **Causal pathways are scored.** Each path gets a "Score": the STRENGTH_LINK weights of its links multiplied, times e^(−0.2·(links−1)). It ranks structural routes; it is not an effect size. The table lists the paths strongest first with "Score", "Links", "Sign", "Weakest link", "Delays" and "Min. confidence".
- **Route summary.** Lines above the table name the strongest positive and the strongest negative route, say when both signs connect the pair (contradiction), and count the disjoint routes among the paths listed (redundancy).
- **Partial-ranking notice.** When the path search stops at its limit, a notice says the ranking covers only the paths found, so "strongest" is not definitive. The robustness results carry the same notice.
- **"Download paths (CSV)"** saves the full path list. Text cells that start with a formula character (`=`, `+`, `-`, `@`, tab, carriage return) get a leading single quote, so a spreadsheet does not run them as formulas.
- **"Test robustness"** runs in the background: 500 perturbed versions of the network (seed 0). For each path it adds how often it is the top route of its sign, keeps its sign and survives (as %), plus the fragile links whose uncertainty most often changes the top route. A result made stale by a changed pair or model is dropped, and repeated clicks do not queue full runs.

## [1.1.0] — 2026-11-22

Boolean attractors at scale. Requires the `sespy` library 1.19.0 (the pin moves from v1.18.0 to v1.19.0).

### Changed
- **Boolean attractors search the feedback core.** The search is exact for a feedback core of up to 20 elements, and it works for any network of up to 200 elements, instead of stopping at 12 elements for the whole network. A header line gives the network size, the core size and whether the basins are exact or estimated.
- The search runs as a background task, with "Computing attractors…" while it runs. A Run made stale by a later Run is skipped before it starts.
- **Sampled fallback.** When the core has more than 20 elements (the Caribbean template's has 64), the tab says so and runs the whole network from 2000 random start states (seed 0, at most 1000 steps each). It lists the attractors reached with their hits and basin fraction, plus a note with these settings and the number of unsettled trajectories. The settings are fixed. Networks above 200 elements get no Boolean search.
- **All-off result.** When the only attractor is every element off (as for the sample project), the tab shows one sentence instead of a one-row table.
- The attractor tables show at most 100 rows, those with the largest basins, with a notice when more were found.

### Removed
- The "Max nodes (cap on 2^N search)" slider. The limit is fixed and applies to the feedback core.

## [1.0.1] — 2026-11-21

Deploy hardening for the split cutover; no user-visible change.

### Fixed
- `deploy.sh`: a re-run now finishes a half-done cutover (a stray monolith `sespy/logs` is set aside instead of aborting).
- `deploy.sh`: the library is staged with `git archive v$PIN`, so only tracked files ship.
- `deploy.sh`: `.old` is restored over a non-package directory.
- `deploy.sh`: refuses to run while `sespy_app.retired` exists (an interrupted rollback).
- `deploy.sh`: the "not a sespy-app checkout" and "two feedback stores" aborts now point to `deploy/rollback_to_monolith.sh` and `deploy/ROLLBACK.md`.

### Added
- `deploy/rollback_to_monolith.sh` and `deploy/ROLLBACK.md`: a tested rollback to the monolith 1.17.x. It renames first and never deletes a feedback store.
- After the monolith redeploy, the rollback stops with exit 7 (the layout chain changes nothing) while `sespy_app.old/logs` or `sespy_app.incoming/logs` holds a store left by an interrupted deploy. It warns when `DEPLOY_MOSAIC_DIR` is empty, because MosaicSES then must be restarted by hand. `ROLLBACK.md` adds recovery steps for exit 4 and exit 7 (including the cutover-day state, with the store in `sespy_app.incoming/logs`).

## [1.0.0] — 2026-11-20

The app moved out of the SESPy repository into its own (`sespy_app` package, `app.py`, tests, deploy script, manual). It depends on the `sespy` library v1.18.0 for the analysis code, data structures, translations and reference data. About shows both versions: the app and the library. No user-visible behaviour change.

## [1.17.1] — 2026-11-19

Internal: library code no longer needs Shiny (translator and reference-data reads split into `sespy.ui_i18n` / `sespy.ui_r_kb`); no user-visible change.

Deploy note: deploy to laguna only after the MosaicSES bridge release is live (MosaicSES must import the reactive translator from `sespy.ui_i18n`).

## [1.17.0] — 2026-11-15

Roadmap K1b (connection-scorer parity; R-parity roadmap §2 K1b). The SES
Wizard's rule-based connection suggestions now equal what the R app's
`generate_connections` produces (ML model off), against R **v1.35.6**
(`d1a655a`), the release laguna runs. No schema change (schema stays 9).

### Added
- **R's connection and synonym knowledge base** ships with SESPy as
  `sespy/data/r_kb/ses_connection_db.json` (exported from R's
  `data/ses_connection_knowledge_base.R` by
  `scripts/export_r_connection_db.R`). It is pinned together with both R
  sources (`data/ses_connection_knowledge_base.R` and
  `modules/ai_isa/connection_generator.R`) and listed in About → Overview →
  "Reference data" as "vendored".
- **Rule-based suggestions equal R's.** The ten element-type pairs R scores,
  in R's order, with R's knowledge-base lookup, synonym matching, relevance
  and polarity; threshold 0.3 and a cap of 15 suggestions, as in R.
- **Strength and Confidence** on every rule-based suggestion (R's values:
  weak/medium/strong and 1 to 5).

### Changed
- Suggestions and their order now match R's. The wizard table shows Strength
  and Confidence (1 to 5) for rule-based rows; the Claude table's 0 to 1
  column is now called "Score". The help text is rewritten in all nine
  languages.
- **Accepted suggestions save R's strength and confidence** (they were always
  medium and 3 before). The merge of rule-based and Claude rows is unchanged:
  the higher relevance wins, a tie keeps the rule-based row.
- **Responses → Marine Processes & Functioning (R→S) is no longer a rule-based suggestion,** as in R;
  the optional Claude path can still propose it.
- `ConnectionSuggestion`: the 0 to 1 field is renamed `relevance`, with new
  `strength` and integer `confidence` fields.
- The connection-database read is recorded in `metadata.reference_data`.
- `sespy/connection_keywords.json` is removed (it held R's unused
  basic-relevance lists).

### Known differences from R
- **Reversed or flipped rows are reworded with two generic translated verbs;**
  untouched rows use R's English verb table.

### Deferred
- R's regional recommendation lines (P14) and the "Focus Topics" rename.

### Rollback
A plain redeploy of v1.16.0. There is no schema change (SCHEMA_VERSION stays
9) and the R pin is unchanged (v1.35.6).

## [1.16.0] — 2026-11-14

Roadmap K1 (general knowledge-base parity; R-parity roadmap §2 K1). The SES
Wizard now knows what the R app's AI assistant knows about a sea, a habitat
and a set of countries, and reports carry R's "Regional Context" section.
Ports R's `modules/ai_isa_knowledge_base.R`,
`functions/ses_knowledge_db_loader.R`, `functions/country_governance_loader.R`
and `functions/kb_report_helpers.R` with the Regional Context part of
`functions/report_generation.R`, against R **v1.35.6** (`d1a655a`), the release
laguna runs. Project schema 9.

### Added
- **SES Wizard: knowledge-base suggestions** in the seven free-text steps
  (Drivers to Responses). Up to 12 suggestions appear as buttons above the
  rows, with the items, order and source badges of R's
  `get_context_suggestions`: **KB** (from the knowledge database), **GOV**
  (governance, from the selected countries) and **SE** (socioeconomic), each
  with R's tooltip. A caption names the context, e.g. "(tailored for Baltic
  Sea - Coastal lagoon)". Clicking a suggestion fills the first empty row (or
  adds one); clicking a lit suggestion clears every row holding that text. A
  row typed by hand with the same text lights the suggestion too. Parity
  with R is tested on all 69 sea × ecosystem choices over 3,864 cases.
- **SES Wizard: countries from R's governance database.** The Countries step
  lists the countries R lists for the chosen sea, in two groups, "EU Member
  States" and "Non-EU Countries". The values are ISO codes and the click order
  is kept, as in R. Changing the sea drops countries the new sea does not
  offer.
- **SES Wizard: Countries and Main Issue can be skipped,** as in R: a "Skip
  This Question" button, and Next with nothing selected is accepted. The
  other steps still need an answer.
- **Export Report: Regional Context section** in the preview, HTML, PDF and
  Word, with R's content: the site's ecological context and its key
  DAPSI(W)R(M) elements (relevance 0.8 and above), the scientific evidence
  the knowledge base holds for the project's connections, the relevant
  governance frameworks and the country-specific governance groups. A
  checkbox, "Include Regional Context" (on by default), turns it off. The
  headings are English in every language, as in R. A sea without knowledge-base
  contexts (Irish Sea, East Atlantic) gets the governance part only.
- **About → Overview: "Reference data".** One line per R file the app reads:
  where it comes from (vendored or shared), the R release, the live R version
  when known and the first 8 characters of its hash.
- **Reference-data layer.** R's `ses_knowledge_db.json` and
  `country_governance_db.json` ship with SESPy under `sespy/data/r_kb/`, with
  a manifest naming the R release. On a server they can be read live from the
  R app's `data/` directory instead (`SESPY_R_DATA_DIR` in
  `APP_DIR/server_settings.env`; an environment variable of the same name
  wins, and `off` or an empty value turns the override off). A missing or
  invalid live file logs a warning and the shipped copy is used. Each session
  keeps the data it started with, so a change on disk never alters a running
  session.
- **Provenance.** A saved project records which reference data it used
  (`metadata.reference_data`: source, hash, version and R tag per file, only
  for files the session actually read). Loading a project saved with
  different reference data shows a warning, and says so when the original
  data is not available on this server.
- **Live reference-data check.** `tests/parity/check_live.py` checks the live
  R data files on the server: it blocks on unreadable or invalid files and on
  a shipped copy that differs from its pin, and warns on content drift.
  `deploy/deploy.sh` runs it before every deploy (see "Deploy notes"); run it
  by hand with `--fetch` after an R deploy.

### Changed
- **Project schema 9** (`metadata.reference_data`). Every save and autosave is
  stamped `min_sespy_version` 1.16.0, also when no reference data was read. An
  older SESPy opens a 1.16 file with its "newer SESPy" warning and without
  autosave (see "Rollback").
- `sespy/regional_seas.json` keeps sea names, ecosystem types and common
  issues; its country lists and EU codes are gone (the governance database
  replaces them). The Claude prompt names the selected countries from the
  governance database.
- **R pin moved to v1.35.6** (`d1a655a`), with all 103 changed R paths since
  v1.33.0 triaged in `docs/parity/R_SYNC.md`. The sync script now also
  vendors the two R data files, writes their manifest and pins the K1 test
  fixtures.

### Known differences from R
- **Countries changed** to R's lists (governance database, checked against
  `countries_by_sea`). Lists drop countries the old SESPy list offered:
  Atlantic loses US, CA and NO; Pacific loses CN, JP, ID, PH, CL and US;
  Caribbean loses FR and NL (their territories GP, MF and MQ are listed
  instead, as EU members); East Atlantic loses IS and NO; North Sea loses FR.
  They gain: Atlantic AR, CV, FO, GL, SN, UY; Pacific FM, KI, MH, NR, PW, SB,
  TO, TV, VU, WS; Caribbean AG, CR, DM, GD, GP, GT, HT, KN, LC, MF, MQ, NI,
  PA, PR, VC, VI; East Atlantic GM, GW; Indian MU, SC, SO, YE; Arctic FO, GL.
  Names are R's `name_en`: "Denmark (Greenland)" becomes "Denmark", and the
  "France (overseas)" and "Netherlands (overseas)" entries are gone, which
  also changes the Claude prompt text for those picks.
- **No Select All / Clear All** on the Countries step: the two groups are
  selectize option groups instead of R's EU/non-EU buttons.
- **The Main Issue step keeps its name.** R 1.35.2 renamed it "Focus Topics";
  that rename is not ported (a follow-up). R ignores the issue for
  suggestions since 1.35.0, and so does SESPy.
- **Suggestion buttons, compared with R:**
  - the caption names the sea in English (SESPy has no per-sea
    translations);
  - there is no "AI suggested options" heading or click hint (those R keys
    are not vendored);
  - there is no "Other" button and no custom list: the free-text rows do
    that job;
  - there is no cap on the number of elements (R caps it by user level);
    the optional Claude connection scoring still skips projects of more
    than 200 elements and uses rule-based scoring, as before;
  - a suggestion lights up from typed text that has not been saved yet, and
    matching compares the text with surrounding spaces removed (case
    matters);
  - tooltips are the browser's native tooltip, and the badges use SESPy
    colours.
- **Unsaved step text is discarded by Back** (Next saves a step); R has no
  unsaved state.
- **The Greek "Skip This Question" label is half English,** copied verbatim
  from R.
- **R's regional recommendation lines** from the knowledge base are not in
  the report; they are deferred to P14 (Report preparation).
- **Line breaks in the report's evidence table:** a line break inside a cell
  becomes a space, so each connection stays one row. R pastes it as is. The
  vendored knowledge base has no line breaks, so the output is identical on
  its data; only a user label with a line break differs (R then emits a
  broken table).
- **R's sea-and-habitat lookup is reproduced exactly, quirks included**
  (e.g. every Pacific choice resolves to the island/atoll context, every
  Indian Ocean choice to the coral-reef context). The quirks are drafted as
  upstream R issues (`docs/parity/upstream-drafts/k1-r-issues.md`).

### Deferred
- **K1b** (v1.17.0): connection-scorer parity with R (run with its ML model
  off) and R's connection and synonym knowledge base.
- R's regional recommendation lines (P14) and the "Focus Topics" rename.

### Corrected
- The 1.13.0 entry said R's AI generator suggests the extension pairs R→R,
  P→P and MPF→MPF and that K1 would add them. R's live wizard never does: its
  only call of `generate_connections` passes no sea or habitat, so the
  knowledge-base seeding path never runs. SESPy does not add them either.

### Rollback
- **Policy: forward-fix.** From 1.16.0 every save is schema 9. After a
  rollback to 1.15.x, files saved by 1.16.0 (SESPy projects and MosaicSES
  compartments) open as "newer SESPy" files and autosave refuses to overwrite
  them. Roll back only before users have saved; afterwards, fix forward.
- **Procedure** (to v1.15.1, the version live before this release). From the
  current checkout:
  1. `git worktree add <abs-dir> v1.15.1`
  2. `DEPLOY_REPO_ROOT=<abs-dir> deploy/deploy.sh --rollback`
  3. Unset `DEPLOY_REPO_ROOT` afterwards. It must be an absolute path, and
     must never be left in `deploy/config.env`.

  The old tag's own `deploy.sh` has no swap-in-place, which is why the current
  script deploys the old tree. A rollback is never blocked by the live check.
- **Rollback window:** the script swaps `sespy/` first and uploads `app.py`
  second. For a few seconds the K1 `app.py` runs against the old `sespy/`,
  and a worker that starts in that gap fails with an import error. Reload
  once the deploy has finished.

### Deploy notes (operators)
- The deploy runs a pre-flight check of the live reference data
  (`tests/parity/check_live.py`) before anything on the server changes, and
  aborts on a structural problem.
- `APP_DIR/server_settings.env` is created when it is absent (default
  `SESPY_R_DATA_DIR=/srv/shiny-server/marinesabres/data`); an existing file
  keeps its content. Either way it is set to mode 0644 so the app can read
  it. Set `SESPY_R_DATA_DIR=off` there to use the shipped data only.
- The new `sespy/` is uploaded beside the live one as `sespy.incoming`, so a
  worker never sees a half-copied package. The swap itself is two renames in
  one `&&` chain (`sespy` → `sespy.old`, then `sespy.incoming` → `sespy`);
  between them `sespy/` is briefly absent. If a deploy stops there, rerun
  `deploy/deploy.sh`: after the live pre-flight it restores or completes the
  interrupted swap. If that pre-flight aborts (unreadable settings file,
  `check_live.py` failure), rerun with `SESPY_SKIP_LIVE_CHECK="<reason>"` so
  recovery can run.
- Stranded logs from an interrupted deploy are moved to
  `APP_DIR/logs.rescued-<timestamp>` with a warning; merge them by hand.
- The deploy needs GNU `mv -T`, so the server must run Linux.
- `SESPY_SKIP_LIVE_CHECK=<reason>` skips the pre-flight. It is read from the
  environment only, and an empty value counts as unset.
- `DEPLOY_MOSAIC_DIR` (optional) makes the deploy touch MosaicSES's
  `restart.txt` too, so MosaicSES reloads the new `sespy/`.
- The settings file is parsed the same way by `deploy.sh` and the app,
  trimming ASCII whitespace only. Non-ASCII whitespace (U+0085, U+00A0,
  U+2028 and similar) is not trimmed; keep the file plain ASCII.

### Release checklist
- **Before deploying** (no commit): the gitignored `deploy/config.env` gains
  `DEPLOY_MOSAIC_DIR=/srv/shiny-server/MosaicSES`, or MosaicSES is never
  restarted.
- **After deploying:**
  - the worker's `python -s -c "import sespy; print(sespy.__version__)"`
    shows 1.16.0;
  - About → Overview → Reference data shows "R v1.35.6" for both files,
    shared or vendored;
  - from the MosaicSES checkout, `micromamba run -n shiny python
    deploy/verify_live.py --expect-version <v>`, where `<v>` is
    `__version__` in the deployed `MosaicSES/multises/__init__.py` (the file
    `verify_live.py` reads; `multises_app/__init__.py` has no version).

## [1.15.1] — 2026-11-13

Live feedback from the first tester (11–12 November 2026, #16–#22): wizard
safety and explanations, Network Metrics and CLD explanations, and the CLD
now draws the R app's element colours.

### Added
- **SES Wizard: change a suggested connection's polarity or direction**
  (live feedback #17, 2026-11-11: "it would be possible to change the
  polarity ... the word 'enables' is not always suitable"). Ported from the
  R app's connection review. Each suggestion in the review step has a +/−
  switch and a "Reverse" control. A changed row reads with R's neutral
  wording ("drives/increases" or "affects/reduces") instead of the type
  verb, and Finish saves accepted rows as edited.
- **Feedback: the rating is explained** (also #17: "What does Rating in
  the feedback give?"). A line under the slider says it rates how useful
  the tool is (1–5) and helps the developers prioritise. 9 languages.
- **SES Wizard: the confidence score is explained** (live feedback #16,
  2026-11-11: "How is confidence score set in the AI-assisted SES
  Creation?"). A note under each suggestions table says what its
  Confidence column is based on. Rule-based: keyword matches in the two
  element names (none 0.3, one 0.6, two or more 0.9; 0.5 for link types
  with no keyword list). Claude: the model's own estimate. Both say to
  check each suggestion. 9 languages.
- **Network Metrics explains its terms** (live feedback #21, 2026-11-12:
  "terms would not be clear for a beginner"). A line under the metric
  choice says what the selected metric measures (Degree, Indegree,
  Outdegree, Betweenness, Closeness, Eigenvector, PageRank), and
  Social-ecological fit and Governance gap each open with a sentence saying
  what their number measures. All in 9 languages.
- **CLD Visualization: legend** (live feedback #19, 2026-11-12: "There
  should be a legend for the network, showing what each of the elements
  mean"). Above the diagram, every element type present with the colour and
  shape the canvas draws, and the two link colours (+ more leads to more,
  − more leads to less). It follows the element-type filter.
- **CLD Visualization: density explained** (live feedback #20): an ⓘ next
  to Density explains it on hover or keyboard focus. The Nodes, Edges and
  Density labels are now translated (they were English in every language).

### Fixed
- **SES Wizard: finished work could be deleted by mistake** (live feedback
  #18, 2026-11-11: "After answering all the questions of the Wizard and
  pressing continue, the progress was deleted"). Finish kept the elements
  but returned the wizard to its fresh-start screen, whose only button led
  to a "Replace existing SES?" dialog with a "Continue, replace it" button
  that clears the project. After Finish the wizard now shows "Your SES is
  ready" with the element and connection counts, buttons that open CLD
  Visualization and Edit Data, and "Start over". The dialog, ported from
  the R app's "Start over", is now "Start over?" with a warning that all
  elements and connections will be lost and a red "Yes, start over" button.
  Its texts are translated into all 9 languages; before, they were English
  in every language.
- **Network Metrics: "Show top N" seemed to do nothing** (live feedback #22,
  2026-11-12). The slider sets the length of the "Top-ranked elements"
  table, which sat below six summary panels, so nothing visible changed
  near it. The table, distribution and sized network (the outputs the
  sidebar drives) now come first, and the slider is labelled "Rows in the
  ranking table" with a line saying what it changes. Leverage Points uses
  the same label.
- **CLD Visualization drew the wrong element colours.** The pyvis fork
  drops a node's `color` when it also has a `group`, so vis.js painted each
  type from its default group palette (pink Ecosystem Services, purple
  Goods & Benefits, ...) instead of the R app's Kumu colours. The canvas
  now uses the R colours, which the new legend shows. Found while building
  the legend.

## [1.15.0] — 2026-10-23

Roadmap P1b (response register, indicator fields and stakeholder roles;
R-parity roadmap §2 P1b). Ports R MarineSABRES 1.19.0, 1.23.0 (WS-3a), 1.24.0
(WS-4), 1.29.0, 1.30.0 (WS-9a) and 1.32.0 (`TenetSource`), against R v1.33.0
(`4017feb`).

### Added
- **Response Register page** (after Edit Data): R's register of response
  measures in four tabs. Register: add, edit and delete measures with R's
  fields, including the EBM classification and governance section and the
  eleven EBM tenets. Impact Assessment: link measures to the problems they
  address. Prioritization: R's weighted score, the ranked table and the
  effectiveness-versus-feasibility matrix. Implementation Plan: milestones,
  and an Excel export with R's three sheets.
- **Edit panels on Edit Data.** An element (except a Response) gets
  Indicator, Unit, Data source and Policy target, and shows its registry id
  and version; a connection gets its description.
- **Stakeholder roles** (D5.4 actor typology) on the Stakeholders page, with
  a Roles column. The Excel export carries `ne_roles` and `source_id`.

### Changed
- **Project schema 8.** Projects carry the register, the indicator fields,
  stakeholder roles and the stakeholder counter. An older SESPy refuses to
  overwrite a v1.15 file, and says which version it needs, instead of saving
  it without the new data.
- The Excel import's Indicator column now fills the Indicator field, not the
  description.
- Stakeholder IDs follow R's persisted counter, so a deleted stakeholder's ID
  is not handed out again.
- Projects saved from the Caribbean template get their indicators in the new
  field when loaded.

### Deferred
- The indicator registry picker and "Load DA actor list" (P4), the Word
  exports (P6c/P14), the WS-10 workshop (proposed P15) and
  `r_min_app_version` (P1c).

## [1.14.4] — 2026-10-23

From the MosaicSES tester report of 23 Oct 2026.

### Changed
- **The intervention simulation leaves out the elements removed above.**
  It always ran on the full model, so removing an element (e.g. "Cropland
  cultivation") left the arrivals chart unchanged and could still list the
  removed element. The source picker now offers only remaining elements, a
  different removal clears the previous run, and the summary counts the
  reduced model. The caption says so in all nine languages (the eight
  non-English sentences are machine-written; to review by native speakers).

### Fixed
- **Card headers are white on the dark-blue bar.** Bootstrap's own
  `.card-header` rule (same specificity, loaded after the skin) set the text
  to `var(--bs-card-cap-color)`, the dark body colour. The skin now sets the
  variable.
- **One "data changed — re-run" notice per change.** The Boolean and Dynamic
  Simulation tabs each posted one on the same change; they now share one
  notification id, which Shiny replaces instead of stacking.
- `ui.update_navset` replaces the deprecated `ui.update_navs`.

### Tests
- A source test keeps `update_navs` out (it only warns when called); the
  intervention e2e checks a run with an element removed; the first-run wait
  in the diffusion unit test allows for a cold scipy import.

## [1.14.3] — 2026-10-23

### Fixed
- **pyvis requirement is the fork: `pyvis-optimized>=4.4`, not `pyvis>=0.3`.**
  pip does not count the installed fork (dist `pyvis_optimized`) as `pyvis`,
  so installing sespy into an env that had the fork wrote upstream pyvis 0.3.2
  over it. That is what broke every network view in laguna's shared env on
  2026-10-11 (`'Network' object has no attribute 'get_network_json'`). The
  fork is on PyPI, so a plain pip install now gives the full app.

## [1.14.2] — 2026-10-20

### Fixed
- **The intervention simulation no longer freezes the session on its first
  run.** The first token-diffusion run per server process loads the
  statistics library (~7 s). It used to run inside the click handler, so
  the whole panel hung with no feedback. It now runs in the background (an
  extended task, like the Bayesian network section). The summary shows
  "running the intervention simulation…" at once. A run that a later change
  to the source, the sliders or the model has made stale is discarded rather
  than shown.

### Tests
- The intervention e2e waits on the simulation result, with a 90 s budget,
  instead of a fixed 15 s poll that the cold first run overran under
  full-suite load.

## [1.14.1] — 2026-10-20

### Fixed
- **Module labels now follow the session language.** Inside a module server
  `i18n.get_default()` cached a fresh translator on the module's
  `SessionProxy`, at the process default language. So every panel that
  renders through the global `t()` showed English in a non-English session:
  loops, leverage, metrics, quadrant, simulation, Boolean, BOT, intervention,
  simplify, CLD, ISA data entry, PIMS project and stakeholders, rate
  connections and the AI ISA wizard. This held whether the language came from
  `?lang=` or from the Options switcher. `get_default()` now resolves the
  root session (`session.root_scope()`), so all module scopes share the
  session's translator. Each user still has their own language.

## [1.14.0] — 2026-10-20

Roadmap P2 (curated R templates; R-parity roadmap §2 P2). Ports R
MarineSABRES 1.21.1, 1.22.1 and 1.22.3 (the reviewed curated templates),
against R v1.31.0 (`4b53b7d`).

### Added

- **R's 7 curated templates in the gallery.** The Templates panel now has
  two groups: "MarineSABRES templates" (Caribbean Island, Climate Change,
  Coastal Lagoon, Fisheries, Offshore Wind Energy, Pollution, Tourism — 320
  links in total) and "SESPy examples" (SESPy's own 4). R's names carry the
  suffix " (MarineSABRES)"; "Coastal Lagoon (MarineSABRES)" is R's
  aquaculture template.
- **Badges** on each MarineSABRES card: category (R's rule: Multi-Stressor,
  Extraction, Recreation, Production, Pollution, Climate, Energy or
  General), complexity, template version and regional sea, plus an "About
  this template" section with the source and usage notes. Category and
  complexity labels are translated into all 9 languages.
- **`python -m scripts.sync_r_templates`** re-converts the templates from an
  R git checkout (read with `git show`, never checked out) and rewrites the
  fixtures, the pin and the R_SYNC.md block together; `--check` reports
  drift and a unit test guards it. Off-rule links or type mismatches in a
  future R release fail the sync unless they are explicitly accepted.

### Changed

- R pin moved from v1.29.0 to **v1.31.0** (`4b53b7d`); the pinned files are
  unchanged. R's `functions/template_loader.R` is now pinned too, and a
  parity test checks the category rule against it. R's changes since v1.29.0
  are triaged in `docs/parity/R_SYNC.md`.
- R template mapper hardening: `connections` that is not a list and a
  connection that is not an object raise a clear error; integer element ids
  (including 0) and integer connection endpoints now match.

### Deliberate differences from R

- No complexity filter (R's user levels come with P12) and no preview or
  customise-before-load step (P13); templates load directly.
- Category and complexity labels are translated (R shows the English value).
- Template names, descriptions, sources and usage notes stay in English.

## [1.13.0] — 2026-10-17

Roadmap P1a (link rules, schema v7, R template mapper; R-parity roadmap §2
P1a). Ports R MarineSABRES 1.17.1, 1.18.0, 1.22.0 (N26/N61/N62) and 1.22.3,
against R v1.29.0 (`e33faea`).

### Added

- **DAPSI(W)R(M) link rules.** SESPy now knows R's rule table: which type
  pairs are canonical (offered as suggestions), which are valid extensions
  (A→A, P→P, MPF→MPF, R→R, D→P) and the default polarity of each pair.
- **Edit Data pre-fills polarity** when you pick a source and a target
  (for example Pressures → MPF is "−"). You can change it before adding the
  link; changing either end re-seeds it. Both pickers now start on
  "— choose —".
- **Off-rule links are allowed, with a warning.** Edit Data shows a note for
  a pair outside the framework (for example Drivers → Goods & Benefits); the
  link still saves. Loading a project, a template or an Excel/QSEM import
  accepts such links, as R does, and logs them.
- **Responses → Marine Processes & Functioning** is a canonical pair
  (Rule 12). The rule-based and Claude suggestion backends now propose it.
- **Project schema v7.** Connections keep a free-text `description`, and
  elements keep fields SESPy has no column for in `r_extra`. Both are written
  only when non-empty. Project metadata gains `origin`, `r_template_version`
  and `min_sespy_version`. Every save stamps `min_sespy_version`, so an older
  SESPy warns before dropping data; `origin` and `r_template_version` are
  recorded by the R template mapper.
- **R template mapper** (`sespy.r_template_mapper`), a library function that
  converts R `*_SES_Template.json` files without loss. The 7 R templates are
  test fixtures pinned by hash (`docs/parity/R_SYNC.md`); adding them to the
  gallery is P2.
- **Excel import** reads connection `description`/`rationale` columns,
  Kumu's `Label` column for polarity, and R's element type names (Driver,
  State, Welfare, Measure, ...).

### Changed

- Boolean analysis clamps the node limit on the server to the slider's
  range (4–12), and library callers to at most 20 nodes.
- "Save project info" keeps every other project field.

### Deliberate differences from R

- SESPy keeps connection descriptions from templates (R drops them).
- SESPy keeps element `type` labels and extra fields in `r_extra` (R ignores
  them).
- The mapper rejects a duplicate link in a template (R keeps the last one).
- Excel import marks an imported Measure with `r_kind = "measure"`.
- Excel type names match case-insensitively, after trimming spaces.
- A Kumu `Label` starting with "−" (U+2212) also counts as negative.
- SESPy suggests canonical pairs only. R's AI connection generator has a
  knowledge-base seeding path that could add the extension pairs R→R, P→P
  and MPF→MPF, but R's wizard never runs it (it passes no sea or habitat), so
  R does not suggest them either. (Corrected in 1.16.0: this line said R
  suggests them and that K1 would add them; K1 dropped them.)
- The Boolean slider stays at 12 nodes (R allows 20) until P7a makes the
  search non-blocking.

### Compatibility

- SESPy 1.12.3 opens a 1.13.0 project with its "newer SESPy" warning and
  without autosave, because it would drop the new fields. A native project
  with no descriptions or `r_extra` still opens in 1.12.2.

## [1.12.3] — 2026-10-17

Roadmap P0b (forward compatibility; R-parity roadmap §2 P0).

### Fixed

- **A project saved by a newer SESPy is no longer silently stripped.**
  Such a file still loads, but the fields this version does not understand
  are lost on load. A warning now says so, and names the file format or
  SESPy version the file needs. It appears on every load of such a file,
  from Load Project or Recent Projects. Autosave is off for that project,
  so it cannot replace your last good autosave with the reduced copy. Save
  Project still works, but warns and names the copy
  `…-older-format.json`, so it is not mistaken for the original. Saving it
  does not clear an earlier autosave.
- An element field from a newer SESPy no longer makes the whole file fail
  to load; unknown element fields are skipped, as connection fields
  already were. A malformed version stamp never blocks a load.
- `packaging` is now a declared dependency (it was only arriving through
  Shiny).

## [1.12.2] — 2026-10-16

### Security

- **Autosave no longer hands one user's work to another.** On the server
  every session runs as the same OS user, so the single autosave file
  (`~/.sespy/autosave.json`) was shared by all visitors: anyone who opened
  SESPy within 24 hours of someone else's edit was offered "Restore" for
  that other person's project. Each browser now keeps a random token in
  its localStorage and only ever sees the autosave stored under the hash of
  that token (port of the R app's 1.20.1 N7 fix). Nothing is autosaved or
  offered before the token has arrived and that browser's recovery check
  has run, and there is no shared fallback without a token.
- Autosave files sit in an owner-only directory (`~/.sespy/autosaves/`,
  0700, files 0600) and are deleted after 72 hours.
- **Recent Projects is per browser too**, for the same reason.
- The old shared `autosave.json` and `recent.json` are deleted on the first
  session after the upgrade: they cannot be attributed to anyone.
- A newer-format autosave can no longer stop the recovery check (a
  `TypeError` from an unknown field escaped it).

### Fixed

- **Intervention BBN evidence line names its nodes.** It listed bare ids
  (`Evidence: D001 high`) while the pickers above it and the target line
  below it both showed `id · label`. All three now agree:
  `Evidence: D001 · Tourism demand high`.
- **The per-route table fits its panel again.** Its numeric columns were
  headed "solo baseline", "solo posterior" and "solo delta", which made the
  table wider than the area it sits in: it scrolled sideways, but the last
  column sat past the edge and was cut off in the manual screenshot. The
  headers now read "baseline", "posterior" and "delta", since the section
  heading and the legend under it already say these are per-route values.
- Internal: the Intervention module's three multi-selectize reads share one
  coercion helper, and the focus check tests for `None` explicitly instead
  of relying on truthiness.
- Tests: eleven end-to-end scripts clicked the navigation before waiting for
  it, falling back to a 30-second default against a navigation that needs
  about 32 seconds to render on an idle machine; each now waits explicitly.
  The remaining 10-second waits on topbar modals are 30 seconds, matching the
  feedback modal's. Timeouts only, no assertion changed.

## [1.12.1] — 2026-09-13

- **Cheaper posterior links.** `link_params` reads the Beta mean directly
  from the rating counts instead of the full polarity posterior, so a rated
  edge no longer costs two scipy quantile calls (values unchanged, pinned by
  a new equivalence test).
- The Intervention BBN sidebar text now mentions the rater-posterior
  option (nine languages).
- Tests: the topbar e2e waits longer for the feedback modal inside the
  full runner; the unrated unknown-polarity noisy-OR test is named for what
  it covers.

## [1.12.0] — 2026-09-12

- **BBN link probabilities from rater posteriors (Intervention).** An
  opt-in checkbox derives each rated link's sign probability (Beta
  posterior) and expected strength (Dirichlet posterior) from the Option A
  rater posteriors, with the sign marginalised inside the noisy-OR; an
  evenly split link carries no information, unrated links keep the stored
  values, and the summary counts the rated links. The cycle cut and the
  per-route chains use the same mode. Library: `link_params`, `_noisy_or`,
  `link_mode` on `path_set_dag`, `model_from_dag`, `build_path_bbn`,
  `attribute_paths`. Stored mode is bit-identical to v1.11.0 for '+'/'−'
  links (a '?'-polarity link now ranks at 0 in the cycle cut).
- Manual: sections 19 and 43 updated.

## [1.11.0] — 2026-09-11

- **BBN extra evidence (Intervention).** "Also high" / "Also low" pickers
  fix further path-set elements alongside the forward/diagnostic preset;
  elements outside the paths are ignored and listed, conflicting picks
  block the run. Library: `merge_evidence`, `focus_node`.
- **Effect per route.** A second table gives, for each causal path on its
  own, the focus element's baseline, posterior and change (solo values
  that do not add up to the joint change). Library: `attribute_paths`,
  `model_from_dag` (the CPT builder factored out of `build_path_bbn`).
- Manual: section 19 and 43 updated; new screenshot `intervention_bbn.png`.

## [1.10.0] — 2026-09-08

- **Bayesian consensus (Rate Connections).** Opt-in checkbox showing a Beta
  posterior P(+) with its 95% credible interval and a Dirichlet posterior
  strength per connection, ratings weighted by rater confidence. The
  contested criterion under the toggle is "interval straddles 0.5". The
  stored consensus is untouched. Library: `polarity_posterior`,
  `strength_posterior`, `bayesian_consensus`, `bayesian_contested`.
- **Posterior sign flips (Loop Analysis).** `uncertainty_scores(flip_mode=
  "posterior")` flips edge signs by the rater posterior instead of the
  confidence heuristic; unrated edges keep the heuristic.
- **Bayesian inference (Intervention).** A binary noisy-OR belief network
  over the acyclic causal paths between two chosen elements, exact
  inference via pgmpy (new optional extra `sespy[bayes]`), forward and
  diagnostic queries, cut links reported. Library: `sespy/bayes.py`.
- Manual: sections 10, 12, 19 updated; new section 43 (Bayesian options);
  screenshots regenerated.
- Deployment note: the laguna env needs `micromamba install -n shiny pgmpy`
  once (run as the env owner), verified as the `shiny` user with
  `python3 -s`, before this release. conda-forge pgmpy does not pull
  pytorch; if pytorch is present in the env the first inference per worker
  takes 35–65 s in a background thread (~350 MB RSS), otherwise a few
  seconds.

## [1.9.1] — 2026-09-05

- Contextual Help: the manual section is cleared when the panel closes. In
  1.9.0 Shiny suspended the hidden output, so the text lingered invisibly in
  the page after the first use (found by the post-deploy production check).
  The topbar e2e now asserts the section is empty after closing.

## [1.9.0] — 2026-09-05

- **Contextual Help.** The Help button now opens a right-hand side panel
  (Shiny 1.7.0 offcanvas, 540 px, no backdrop) that stays open while you
  work. It holds the workflow paragraph, the pointer to the manual, and the
  manual section for the panel currently open — screenshot included — plus
  a link that opens the full manual in About → Manual. The section is
  rendered only while the panel is shown, so a closed panel leaves no hidden
  text on the page. Nine-language labels (`help.this_panel`,
  `help.full_manual`).
- Library: `manual_section(label)` slices a Part II section out of
  `docs/MANUAL.md` by its navigation label (pure; unit-tested for every
  panel). The panel is mounted in the page body via `pre_panel_slot`; inside
  the title bar a fixed-position panel was mis-placed.
- Test note: the Help e2e reads the panel with `textContent` — Shiny renders
  outputs with `display: contents`, whose subtrees Chromium's `innerText`
  skips.
- The Shiny 1.7 plan's three remaining deferred items are recorded as
  no-ops until the next Shiny release (no `output_text_verbatim` use, no
  tab-id-dependent selectors, extended-task fix unreleased).

## [1.8.2] — 2026-09-05

- Shiny 1.7.0 **test mode** adopted for the e2e suite: `tests/run_e2e.py`
  starts the app with `SHINY_TESTMODE=1`, the Network Metrics module exports
  its cascade result to the session snapshot (`export_test_values`, a no-op
  outside test mode — the key is namespaced `metrics-metrics_cascade`), and
  the metrics e2e asserts the threshold node, early-warning node and
  first-step drop as numbers read from that snapshot through a small async
  helper (`tests/_testmode.py`) instead of scraped text.
- Deprecation guard hardened after review: the import-time check runs in a
  fresh interpreter (in-process it could never fail once modules were cached),
  distinguishes a missing optional dependency from a real deprecation, and
  the source scan now includes the repo-root `app.py`; the test-mode unit
  test skips cleanly where `pyvis.shiny` is absent (pip-only CI).
- `CLAUDE.md` points coding agents at Shiny's bundled skills
  (`shiny skills path shiny-for-python`). No user-visible change in the app.

## [1.8.1] — 2026-09-05

- Shiny for Python 1.7.0: every `@render.download` renderer (report HTML/PDF/
  DOCX, Save Project, the three stakeholder exports, the BOT CSV) is now
  `@render.download_button`, which 1.7.0 introduced and pairs 1:1 with
  `ui.download_button()`. No user-visible change; the deprecation warning that
  1.7.0 printed on every session start is gone. Floor pin raised to
  `shiny>=1.7`.
- New guard test, `tests/test_no_deprecations.py`, with two checks: a static
  source scan fails the suite if any file still calls the deprecated
  `render.download(...)` (trailing paren, so it does not match
  `render.download_button(...)`), and a fresh-interpreter import check fails
  if importing any `sespy` module raises a module-level
  `ShinyDeprecationWarning`. The scan is what actually catches this
  migration's four sites, because the app's download renderers are defined
  inside `@module.server` functions, which only run per-session — a plain
  import never instantiates them, so the import-time check alone cannot see
  a deprecation nested inside a server function. Together the two checks
  catch a reappearance of this exact deprecated call anywhere, and any
  future *module-level* Shiny deprecation at upgrade time; a future
  deprecation that only fires per-session inside a server function would
  need a further check (e.g. a mock-session harness), which is not yet in
  place.

## [1.8.0] — 2026-09-05

- New **user manual**, `docs/MANUAL.md`, rendered as the *Manual* tab of the
  About dialog and readable on GitHub: getting started, every one of the 19
  panels (purpose, controls, outputs, how to read the result, caveats), the
  scientific background of each analysis with the places SESPy departs from
  the published method, a verified bibliography (method foundations plus the
  2026 literature-alert papers by feature and release), and an appendix with
  file formats, URL parameters, a glossary and known limitations. English
  only; the About tab labels are translated in all nine languages.
- About dialog rebuilt: a curated *Overview* replaces the verbatim README
  dump, *Manual* is new, *Changelog* stays. `docs/screenshots/` is now served
  as a static route so the manual's relative image paths work in-app; the
  old README screenshots inside About were broken images.
- Screenshots regenerated for v1.8.0 by a new `tests/make_docs_screenshots.py`
  (Playwright, 1280×900, sample project, gated blocks run first): one capture
  per panel plus cascade, Monte Carlo and About states. The June 2026 set is
  replaced; `qsem_import.png` and `rate_connections.png` are gone.
- Help dialog points to About → Manual. `deploy.sh` ships the manual and its
  screenshots.
- The manual was fact-checked by a 65-agent review workflow (five lenses, two
  refuters per finding); 34 corrections landed before release, several of
  them to statements about the sample project and the tier/realm mappings.
- Tests: `tests/test_manual.py` keeps the manual honest (every referenced
  image exists, every nav panel has a section, every docstring DOI is in the
  references, the version line tracks the package, the static mount is
  pinned); the topbar e2e opens the Manual tab and asserts an image loads.

## [1.7.0] — 2026-09-05

- New **KL-divergence early warning** on the cascade vulnerability block
  (#25, after Kraehling 2026, doi:10.21203/rs.3.rs-9204974/v3): each removal
  step now reports the smoothed KL divergence of the surviving graph's degree
  distribution from the previous step's, as a `KL` column, and a bold line
  names the early-warning node — the first step whose KL exceeds twice the
  running median of all earlier steps (two earlier steps required). The line
  always prints both the early-warning step and the cascade-threshold step.
- Limitation, stated plainly: the rule cannot fire before step 3, and removal
  runs in descending leverage order, so on hub-shaped models the lccf
  collapse is step 1 and the KL departure can only follow it. On the sample
  project: threshold at step 1 (MPF1), departure at step 7 (D002) — a
  post-threshold departure, not a precursor. The signal earns its name when
  the connectivity collapse comes late in the removal order.
- Purely additive in the library: `lccf`, `loop_count`, `delta_lccf` and
  `cascade_threshold_node` are byte-identical to 1.6.x; the baseline row
  carries no KL (the first step is measured against it); the trivial shape
  gains `early_warning_node: None`. Nine-language strings for the two new
  lines; the caption defines KL.

## [1.6.2] — 2026-09-04

- Post-release review of #26 (workflow: four lenses, two refuters per
  finding) confirmed two defects, both fixed:
  - The distributed/concentrated verdict split on the raw entropy while the
    sentence printed it to 2 dp, so 0.497 read "concentrated … 0.50" and
    0.500 read "distributed … 0.50". The split is now taken on the rounded
    value, through a pure `governance_concentration_verdict()` helper that is
    unit-tested on both branches and at the boundary.
  - The metrics e2e's actor rank-order check was still vacuous after 1.6.1:
    it sliced the block text at the first "influence", which sits in the
    heading, so the sentence's "R002" satisfied it. It now reads the table
    element's own text.
- Placeholder parity of the two verdict strings is asserted across all nine
  languages.

## [1.6.1] — 2026-09-04

- New one-line **governance concentration** verdict above the "Governance
  actor influence" table on the Network Metrics card (#26, after Heredia et
  al. 2026, doi:10.21203/rs.3.rs-10195628/v1): whether governance power is
  distributed across the actors or concentrated in one, with the dominant
  actor's share and the normalised Shannon entropy of the influence shares.
  "Distributed" is worded at normalised entropy ≥ 0.5. On the sample project:
  concentrated in R002 (share 0.99 of 2 actors, entropy 0.10).
- Shares come from a softmax over the actor-influence composite rather than
  the issue's min-shift normalisation: the latter pins the weakest actor's
  share to zero by construction, so every two-actor model would read as fully
  concentrated. Library: `governance_concentration()` returns n_actors,
  shannon_entropy, normalised_entropy, gini, dominant_actor, dominant_share
  (None-filled below two actors); `governance_actor_influence()` is called
  unchanged.
- Test hygiene (intended, but not achieved until 1.6.2): the metrics e2e
  was meant to check actor rank order on the table alone, since the new
  sentence names the dominant actor above it.

## [1.6.0] — 2026-09-04

- New button-gated **"SES subsystem modules"** block on the Network Metrics
  card (#24, after Pinheiro et al. 2026's HyperMod,
  doi:10.1098/rspb.2026.1348): detects cohesive multi-tier subsystems —
  hypermodules — by module congruence across the three bipartite tier
  projections (ecological / social / governance), listing each with its tier
  composition and member labels plus a hypermodularity score. On the sample
  project: two hypermodules covering 9 of 17 typed elements.
- The congruence procedure deliberately deviates from the issue as filed,
  and both deviations were measured rather than argued: the issue's literal
  "same module in ≥2 of 3 projections" is vacuous on pairs (a cross-tier
  pair co-occurs in exactly one projection), so congruence works through
  hinge-tier nodes; and a flat two-shared-hinges threshold returns zero
  hypermodules on the shipped sample and structurally cannot fire on
  chain-shaped models, so the threshold is size-aware (two, or one when
  either module only has one hinge-tier node). The whole procedure is a
  documented reconstruction — the paper was unreachable — flagged in the
  spec, the docstring and the UI caption.
- Deterministic end to end: greedy modularity (no RNG, no seed), sorted
  construction everywhere networkx looks, membership merged to a partition.
  Established empirically at review: six hash seeds bit-identical, thirty
  construction-order shuffles identical, all merge orders over two hundred
  random candidate collections collapse to one partition.
- Every degenerate route has its own translated explanation (no cross-tier
  coupling / only one tier pair connected / tiers connected but nothing
  co-clusters), so a zero result is never a bare empty table. Library:
  `hypermodules()` and the `_TIER` partition, whose governance tier matches
  `governance_gap()`'s layer exactly; `_SUBSYSTEM` is untouched.

## [1.5.0] — 2026-09-04

- New on the Leverage Points panel (#23): the Meadows realm column is now
  **loop-aware** — an Activity that participates in a detected feedback loop
  reports Feedbacks rather than Design, since a variable inside a feedback
  loop acts at the feedback level. Every other type, and an Activity in no
  loop, is classified exactly as before. Deliberately NOT the issue as filed:
  #23's proposed `leverage_depth` column duplicated the shipped realm ladder
  and contradicted it on two of seven element types, so there is one
  classification, made structural, rather than two that disagree.
- New **ALC column** (Adjusted Loop Centrality) beside the leverage composite:
  per node, the sum of the signed structural gains of every detected loop it
  sits in. Positive means amplifying structure, negative damping, zero no
  loop. Not comparable with the leverage score beside it (the caption says
  so). ALC is suppressed, with a note, when a model exceeds the loop-detection
  cap: above it the detected loop subset varies between processes, so the
  sign — ALC's whole meaning — is not reproducible (measured −300/−169/+46
  for one node across three runs). Both source papers were unreachable, so
  the depth semantics and the ALC formula are documented reconstructions;
  ALC's "initiates vs reinforces" half is a recorded gap.
- Library: `loop_gain()` (the signed product `loop_dominance` previously
  computed inline and stripped via `abs()`), `adjusted_loop_centrality()`,
  `leverage_realms()`, `alc_is_truncated()` and a `LOOP_ENUMERATION_CAP`
  constant now wired as the `max_loops` default of `feedback_loops`,
  `cascade_vulnerability` and `uncertainty_scores`, with a source-scan test
  so a hardcoded cap cannot drift back in. `leverage_scores()` and
  `leverage_realm()` are unchanged.
- The eigenvector-centrality numpy fallback no longer logs a WARNING on every
  model. `nx.eigenvector_centrality_numpy` raises AmbiguousSolution for any
  digraph that is not strongly connected — which a causal SES diagram
  essentially never is — so the warning fired five times per report render on
  clean sample data and drowned out the one eigenvector message that matters,
  the all-zeros fallback (still WARNING). Scores were always computed by the
  iterative solver and are unchanged.
- `environment.yml` now requires `networkx>=3.1`, matching `pyproject.toml`.
  The conda file still said `>=3.0`, so a server env rebuilt from it could
  satisfy the spec with a networkx lacking `simple_cycles(length_bound=...)`
  and crash Loop Analysis, uncertainty scoring, cascade vulnerability and the
  v1.4.0 loop-dominance overlay.

## [1.4.0] — 2026-08-30

- **Fix — changes shipped output. Dynamic Simulation propagated influence
  backwards.** `isa_to_numeric_matrix` documents `M[i,j]` as the edge i→j
  (row = source, col = target), but the iterator computes `x_{t+1} = M @ x_t`,
  so a node's next state depended on the nodes it points *at* rather than
  those pointing *into* it. On a two-node A→B graph seeded at A, nothing
  propagated at all. A new `isa_to_dynamics_matrix` (the transpose, oriented
  for iteration) fixes Run Simulation and Monte Carlo in one change. Results
  from those two panels will differ from previous versions: anything
  published from them was computed with influence flowing the wrong way.
  The direction had never been tested — every prior test used identity or
  1×1 matrices, which are transpose-invariant — and now is.
- New opt-in "Show loop dominance" overlay on the Dynamic Simulation panel
  (#22): which feedback loop governs the system changes over a run, so the
  trajectory is shaded by its governing loop and each shift is named by its
  nodes. Loop identity is rotation-invariant and direction-preserving; shifts
  are margin- and dwell-gated, and the step reported is the raw-leader
  crossing rather than the later margin-clear. Timing describes the run, not
  a prediction — it depends on the initial state, and a share is an
  attribution rather than proof of causation.
- i18n: reviewed the Norwegian, Greek and Lithuanian loop-dominance strings.
  Greek called the loop's share a ποσοστό (percentage) beside a summary
  rendering a literal `%`, inviting the share to be read as that number; it
  is now μερίδιο. Lithuanian rendered "timing" as `Laikas` (time), now
  `Pokyčių laikas`.
- Intervention-simulation ranks are now decided by a paired test and no
  longer chain ties down the list (#21). A row shares a rank until it
  separates from the group *leader* rather than merely from its
  predecessor — separation is not transitive, so the old rule merged
  elements that were cleanly apart end to end and could collapse a
  gently-decreasing list toward a single rank. Separation is now measured
  on the per-batch difference between the two elements rather than by
  asking whether their two displayed margins overlap: both are fed by the
  same token draws, so competing sinks honestly tie more often and
  elements sharing an upstream path separate more sharply. Ranks on the
  sample model are unchanged.
- The intervention-simulation bar chart now draws the 95% margin as error
  bars (#20), so the chart no longer implies a precision the table already
  disclaims. Deterministic and single-batch runs carry no margin and draw
  no caps.
- Intervention simulation now reports its own sampling error (#19): each
  element carries a 95% margin (`1501 ±32`) and a rank that statistically
  tied elements share, so a near-tie is no longer displayed as a firm
  ranking, and a net sign of `~` now means "within sampling error" rather
  than "inside an arbitrary 5% band" — the old rule mislabelled balanced
  elements in about 12% of runs.
- New "Intervention simulation" block on the Intervention card (#17): seed
  tokens at any element and watch them diffuse along the causal links —
  negative links flip a token's sign — giving a ranked reach, net sign and
  first-arrival step per element, with a colour-coded chart. Lets two
  candidate intervention points be compared directly (Donlan et al. 2026,
  doi:10.21203/rs.3.rs-10397797/v1).
- New button-gated "Causal pathways" block on the Network Metrics card (#16):
  enumerate the directed simple paths between any two elements with compound
  polarity (odd negatives flip the sign), honest truncation, and a
  positive/negative/ambiguous summary (Applied Soft Computing 2026,
  doi:10.1016/j.asoc.2026.115925 — static layer only).
- Fix: feedback-loop enumeration is now bounded during generation (networkx
  length_bound), so dense imported models can no longer hang Loop Analysis,
  uncertainty scoring, or cascade vulnerability (#18); networkx floor is now 3.1.
- New button-gated "Cascade vulnerability" block on the Network Metrics card
  (#15): sequential removal of nodes in leverage order tracking connectivity
  collapse and surviving feedback loops, identifying the cascade threshold
  node whose loss causes the largest single-step drop (ERL 2026,
  doi:10.1088/1748-9326/ae83cb).
- New "Governance actor influence" table on the Network Metrics card (#14):
  whole-network centrality ranking (betweenness, eigenvector, PageRank, and a
  z-score composite equal to the leverage score) restricted to governance
  elements, revealing dominant vs. peripheral actors (Maritime Studies 2026,
  doi:10.1007/s40152-026-00501-z).
- New "Governance gap" block on the Network Metrics card (#13): directed
  coverage of pressure nodes by governance elements (headline fraction),
  per-layer gap data in the analysis API, and detection of governance elements with no path
  into the ecological subsystem. Operationalises the SENA governance-gap
  concept of Fraga et al. 2026 (Marine Policy, doi:10.1016/j.marpol.2026.107169).
- Language is now per session. The translator was a process-wide singleton, so one
  user switching language changed it for everyone connected to the same server;
  each session now gets its own translator. The initial language is read from the
  `?lang=` (or `?language=`) URL query on connect.
- Autosave, project-save and feedback failures now tell you they failed. These paths
  previously swallowed every exception, so a locked file or an unwritable database
  looked identical to success; they now show a notification and log the cause.
- About box reports the running version instead of a stale installed one (it showed
  1.2.0 through the 1.3.0 release).
- PDF export gives an actionable message when WeasyPrint's native libraries
  (Cairo, Pango) are missing, rather than an unhandled error.
- Fix: element confidence and moving-average window no longer silently rewrite a
  legitimate `0` into the default `3`. In Behaviour Over Time this halved the
  simulated noise on the least certain elements.
- Fix: clearing autosaved data from the Options modal could raise instead of warning
  when the file was locked.
- Two remaining hardcoded English notifications ("Autosaved data cleared.", "Could
  not record feedback.") are now translated in all nine languages.
- Internal: network centrality now logs when a metric degrades to zeros, so silent
  analysis-quality loss is visible.
- Internal: the QSEM sample models are vendored into `data/`, so the QSEM tests run
  everywhere instead of skipping off the author's machine.
- Internal: the e2e suite writes feedback to a throwaway database instead of the
  real (deploy-preserved) store.
- Docs: the `pdf` extra records a conda-forge pitfall — conda-forge's
  "tinycss2 1.5.1" ships 1.4.0 code without the `color5` module that WeasyPrint 67+
  imports, so PDF export dies at import in conda environments. Use `weasyprint=66`
  there. pip installs are unaffected.

## [1.3.0] — 2026-07-06
- Network graph loading spinner: every pyvis network view (CLD, Topology, Leverage,
  Network Metrics, Intervention, Loop Analysis, Simplify) shows a centered
  "Rendering network…" spinner while the graph builds, clearing the moment it draws.
- Import: optional "Assign DAPSIWRM types" for QSEM models — an editable,
  heuristic-pre-filled per-theme mapping table (opt-in, default off) so imported
  models render as a coloured, levelled CLD.
- Fix: imported QSEM / food-web models now render in the CLD. Their nodes use
  non-DAPSIWRM themes (or none), and the DAPSIWRM-only type filter was silently
  dropping every untyped element, so the diagram came up empty. Untyped / custom
  themes the filter doesn't offer are now always shown.
- Title-bar utility cluster: Feedback, About, Options, and Help buttons in the right corner of the app title bar.
- Feedback modal now lists recent feedback below the form (date, category, rating,
  message; newest first, 10 rows, scroll-capped). The listing read is guarded so a
  read-only / unwritable store degrades to an empty table instead of crashing the
  dialog (fixes a server crash when the deployed app user could not write the DB).
- Deploy: the server-owned feedback database (`sespy/logs/feedback.db`) is preserved
  across deploys instead of being overwritten by the local copy.
- Feedback modal writing to a local SQLite store (message, rating, category).
- About modal with Overview and Changelog tabs (rendered from README + this file).
- Options modal: colour theme (Light Marine / Deep Ocean), the language selector
  (relocated here), and autosave controls (enable, clear, last-saved status).
- Help modal summarising the create → edit → analyze → export workflow.
- Internal: the shell stylesheets (skin, cld, themes) are now shipped as `sespy`
  package data and served via a single `HTMLDependency`, so every app embedding the
  shell gets one source of truth (no per-app CSS copies to drift).

## [1.2.0] — 2026-06-26
- Disagreement-aware loops: a loop whose classification hinges on a rater-contested edge shows ⚠.
- Contested-edge styling on the CLD graph (heavier width + ⚠ marker).
- Blind rating mode in Rate Connections (hide peers' ratings until you submit).
- Off-thread uncertainty Monte Carlo (no UI freeze; "computing…" indicator).

## [1.1.0] — 2026-06-25
- Direct `.qsem` import (QSEM web-app JSON node/link graph).

## [1.0.0] — 2026-06-25
- First stable release: 17-module create→edit→analyze→export workflow, QSEM multi-rater
  elicitation, D2D Monte-Carlo uncertainty, social-ecological fit, FCM import, factor
  quadrant, delay-aware loops, Meadows leverage typology.

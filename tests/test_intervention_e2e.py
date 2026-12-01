"""E2E for the Intervention module: select a node to ablate, verify
table updates and network re-renders with greyed-out node."""
import asyncio
import csv
import io

from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")
        await page.wait_for_selector("#sespy_nav_intervention", timeout=60000)
        await page.click("#sespy_nav_intervention")
        # The pyvis network is a SUSPENDED output: its first build starts at
        # the nav click, so wait for the registration, never a fixed sleep
        # (a 2.5 s sleep raced the same init in test_leverage_e2e).
        await page.wait_for_function(
            "() => window.pyvisNetworks"
            " && window.pyvisNetworks['intervention-intervention_network']"
            " && window.pyvisNetworks['intervention-intervention_network'].nodes"
            " && window.pyvisNetworks['intervention-intervention_network'].nodes.length",
            timeout=60000,
        )

        # Network rendered with all 17 nodes (no ablation yet)
        nodes = await page.evaluate(
            "() => window.pyvisNetworks['intervention-intervention_network']"
            ".nodes.length"
        )
        print(f"intervention network nodes (no ablation): {nodes}")
        assert nodes == 17

        # Pick a node to ablate via the selectize widget. Manipulating the
        # underlying <select> via .selected + change-event doesn't propagate
        # through the selectize wrapper to Shiny's input value. The robust
        # pattern is to use Shiny.setInputValue directly (which is what
        # selectize itself does on user interaction).
        await page.evaluate(
            "() => Shiny.setInputValue('intervention-ablate', ['P001'], "
            "{priority: 'event'})"
        )
        # The ablation is a server round-trip that rebuilds the whole pyvis
        # network; wait for the greyed-out node (the same predicate
        # make_docs_screenshots.py polls) rather than a fixed sleep — the
        # 17-node count below is NOT a guard, it equals the pre-ablation count.
        await page.wait_for_function(
            "() => { const s = window.pyvisNetworks"
            " && window.pyvisNetworks['intervention-intervention_network'];"
            " const n = s && s.nodes && s.nodes.get('P001');"
            " return !!n && n.opacity != null && n.opacity < 1; }",
            timeout=30000,
        )

        # Network still has 17 nodes (ablated node is rendered greyed out, not removed
        # from the canvas), but the ablated one has reduced opacity / dashed border
        nodes_after = await page.evaluate(
            "() => window.pyvisNetworks['intervention-intervention_network']"
            ".nodes.length"
        )
        print(f"intervention network nodes (P001 ablated): {nodes_after}")
        assert nodes_after == 17

        # The ablated node's dataset entry should have opacity < 1
        ablated_opacity = await page.evaluate(
            "() => window.pyvisNetworks['intervention-intervention_network']"
            ".nodes.get('P001')?.opacity ?? null"
        )
        print(f"P001 opacity in canvas: {ablated_opacity}")
        # opacity may be 0.4 or might be applied differently; just confirm it was set
        assert ablated_opacity is not None and ablated_opacity < 1.0

        await page.screenshot(path="tests/screenshots/intervention.png")

        # --- Signed propagation (design 2026-11-22), seed 0 ---
        # The table is rebuilt on every run and cleared by any change, so each
        # wait below first sees the idle hint (no table), then the new rows:
        # a table left from the previous run can never satisfy a wait.
        prop_rows = "#intervention-prop_summary table tbody tr"
        no_table = (
            "() => { const s = document.getElementById('intervention-prop_summary');"
            " return !!s && !s.querySelector('table')"
            " && (s.innerText || '').includes('Not simulated'); }")

        async def prop_labels() -> list[str]:
            return await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#intervention-prop_summary table tbody tr td:first-child'))"
                ".map(td => td.innerText.trim())")

        async def prop_headers() -> list[str]:
            return await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#intervention-prop_summary table thead th'))"
                ".map(th => th.innerText.trim())")

        # Ablation first (P001 is still removed from the block above): the
        # propagation runs on the model without it, so its label never shows.
        await page.wait_for_selector("#intervention-prop_source", timeout=30000)
        await page.wait_for_function(no_table, timeout=30000)
        await page.select_option("#intervention-prop_source", "D001")
        await page.click("#intervention-prop_run")
        # The first run per server process imports scipy.stats lazily.
        await page.wait_for_selector(prop_rows, timeout=60000)
        ablated_labels = await prop_labels()
        assert ablated_labels, "propagation table rendered no rows with P001 removed"
        assert not any("Anchor damage" in s for s in ablated_labels), (
            f"removed P001 (Anchor damage) is in the propagation table: {ablated_labels!r}")

        # Clearing the removal must clear the run, as any change does.
        await page.evaluate(
            "() => Shiny.setInputValue('intervention-ablate', [], "
            "{priority: 'event'})"
        )
        await page.wait_for_function(
            "() => { const s = window.pyvisNetworks"
            " && window.pyvisNetworks['intervention-intervention_network'];"
            " const n = s && s.nodes && s.nodes.get('P001');"
            " return !!n && (n.opacity == null || n.opacity >= 1); }",
            timeout=30000,
        )
        await page.wait_for_function(no_table, timeout=30000)

        # Full model: D001 reaches P001 again, which shows the ablation check
        # above tested something.
        await page.select_option("#intervention-prop_source", "D001")
        await page.click("#intervention-prop_run")
        await page.wait_for_selector(prop_rows, timeout=60000)
        headers = await prop_headers()
        assert "Reach" in headers and "Sign" in headers, f"unexpected headers: {headers!r}"
        assert "Reached in % of variants" not in headers, \
            f"uncertainty columns shown before the uncertainty run: {headers!r}"
        full_labels = await prop_labels()
        assert any("Anchor damage" in s for s in full_labels), (
            f"expected P001 (Anchor damage) reached in the full model: {full_labels!r}")
        assert all(" · " in s for s in full_labels), (
            f"Element cells should read 'id · label': {full_labels!r}")
        n_full = len(full_labels)

        # Uncertainty: 200 perturbed versions in a background task.
        await page.click("#intervention-prop_unc_run")
        await page.wait_for_function(
            "() => Array.from(document.querySelectorAll("
            "'#intervention-prop_summary table thead th'))"
            ".some(th => th.innerText.trim() === 'Reached in % of variants')",
            timeout=120000)
        headers = await prop_headers()
        assert "Sign holds in %" in headers, f"expected both uncertainty columns: {headers!r}"
        assert len(await prop_labels()) == n_full, "uncertainty run changed the table rows"

        # CSV: visible, and it carries the uncertainty columns once computed.
        await page.wait_for_selector("#intervention-prop_csv", state="visible", timeout=30000)
        await page.wait_for_function(
            "() => { const a = document.getElementById('intervention-prop_csv');"
            " return !!(a && !a.classList.contains('disabled')"
            " && a.getAttribute('href')); }",
            timeout=30000,
        )
        async with page.expect_download(timeout=30000) as dl_info:
            await page.click("#intervention-prop_csv")
        download = await dl_info.value
        with open(await download.path(), encoding="utf-8", newline="") as fh:
            csv_text = fh.read()
        assert "# source,D001" in csv_text and "reached_share" in csv_text, \
            f"unexpected propagation CSV: {csv_text[:300]!r}"
        assert csv_text.endswith("\r\n"), "propagation CSV should end records with CRLF"
        csv_rows = list(csv.reader(io.StringIO(csv_text, newline="")))
        assert any(r[:2] == ["P001", "Anchor damage"] for r in csv_rows), \
            "CSV keeps separate id and label columns"
        n_errors = await page.evaluate(
            "() => document.querySelectorAll('#intervention-prop_summary .alert-danger').length")
        assert n_errors == 0, "propagation summary shows an error"

        print(f"intervention propagation: OK ({n_full} rows, {len(headers)} columns)")

        # --- Option B: path-set BBN, forward query D001 -> GB01 (2 paths, one
        # '-' hop each, so the target's P(high) must FALL) ---
        await page.wait_for_selector("#intervention-bbn_summary", timeout=15000)
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary"))
        await page.select_option("#intervention-bbn_source", "D001")
        await page.select_option("#intervention-bbn_target", "GB01")
        await page.click("#intervention-run_bbn")
        # The task runs off the flush, so the "computing" line must appear
        # promptly (proves the event loop was not blocked by the import)...
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('computing')", timeout=10000)
        # ...and the result may take up to ~65 s on a fresh server: the first
        # pgmpy import loads torch. 120 s stays under run_e2e's SCRIPT_TIMEOUT.
        await page.wait_for_function(
            "() => { const s = document.getElementById('intervention-bbn_summary')?.innerText || '';"
            " return s.includes('causal paths') || s.includes('pgmpy'); }", timeout=120000)
        bbn_text = (await page.inner_text("#intervention-bbn_summary")).strip()
        assert "2 causal paths from D001 to GB01" in bbn_text, f"unexpected summary: {bbn_text!r}"
        assert "GB01" in bbn_text and "(-" in bbn_text, \
            f"expected a negative delta on GB01: {bbn_text!r}"
        n_rows = await page.evaluate(
            "() => document.querySelectorAll('#intervention-bbn_table table tbody tr').length")
        assert n_rows == 7, f"expected 7 path-set nodes in the table, got {n_rows}"
        # --- Free evidence + per-route effect (design 2026-09-10). Goldens
        # verified 2026-09-11: forward GB01 delta -0.0503; with MPF1 (on both
        # routes) low, -0.2781; both solo routes tie at -0.0301. ---
        assert "(-0.05)" in bbn_text, f"expected the forward golden on GB01: {bbn_text!r}"
        n_paths = await page.evaluate(
            "() => document.querySelectorAll('#intervention-bbn_paths table tbody tr').length")
        assert n_paths == 2, f"expected 2 route rows, got {n_paths}"
        # --- Posterior link mode (design 2026-09-12). The sample has no
        # ratings, so every link falls back to stored values: the golden
        # delta is unchanged and the summary says 0 of 7 rated. ---
        await page.check("#intervention-bbn_posterior")
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived the posterior toggle"
        await page.click("#intervention-run_bbn")
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('causal paths')", timeout=60000)
        post_text = (await page.inner_text("#intervention-bbn_summary")).strip()
        assert "Links from rater posteriors: 0 of 7 rated" in post_text, \
            f"expected the rated-edge line: {post_text!r}"
        assert "(-0.05)" in post_text, f"posterior mode must not change an unrated model: {post_text!r}"
        # Back to stored mode, recomputed, so the evidence block below starts
        # from the same state as before this block.
        await page.uncheck("#intervention-bbn_posterior")
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived untoggling posterior mode"
        await page.click("#intervention-run_bbn")
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('causal paths')", timeout=60000)
        assert "Links from rater posteriors" not in (await page.inner_text("#intervention-bbn_summary"))
        print(f"intervention bbn posterior: OK ({post_text[:80]!r})")
        # selectize hides the underlying <select> (display:none), so the default
        # visible-state wait would time out: wait for presence only.
        await page.wait_for_selector("#intervention-bbn_low", state="attached", timeout=10000)
        await page.evaluate(
            "() => Shiny.setInputValue('intervention-bbn_low', ['MPF1'], {priority: 'event'})")
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived an evidence change"
        await page.click("#intervention-run_bbn")
        # engine already loaded by the run above: no cold-import budget needed
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('Evidence')", timeout=60000)
        ev_text = (await page.inner_text("#intervention-bbn_summary")).strip()
        # Each evidence item carries its label, like the pickers and the
        # target line: "D001 · Tourism demand high, MPF1 · Posidonia meadows low".
        assert "Evidence: D001 · Tourism demand high, MPF1 · Posidonia meadows low" in ev_text, \
            f"unexpected evidence line: {ev_text!r}"
        assert "(-0.28)" in ev_text, f"expected the MPF1-low golden on GB01: {ev_text!r}"
        n_paths = await page.evaluate(
            "() => document.querySelectorAll('#intervention-bbn_paths table tbody tr').length")
        assert n_paths == 2, f"expected 2 route rows after the evidence run, got {n_paths}"
        # The same node high AND low is a conflict: reported, nothing computed,
        # and reported instantly (checked before the engine is touched).
        await page.evaluate(
            "() => Shiny.setInputValue('intervention-bbn_high', ['MPF1'], {priority: 'event'})")
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived a second evidence change"
        await page.click("#intervention-run_bbn")
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('Conflicting evidence')", timeout=30000)
        conflict_text = (await page.inner_text("#intervention-bbn_summary")).strip()
        assert "MPF1" in conflict_text, f"conflict line should name MPF1: {conflict_text!r}"
        n_paths = await page.evaluate(
            "() => document.querySelectorAll('#intervention-bbn_paths table tbody tr').length")
        assert n_paths == 0, f"route table must be empty on a conflict, got {n_paths}"
        # Clear the pickers so the direction-change step below sees the original setup.
        await page.evaluate(
            "() => { Shiny.setInputValue('intervention-bbn_high', [], {priority: 'event'});"
            " Shiny.setInputValue('intervention-bbn_low', [], {priority: 'event'}); }")
        await page.wait_for_timeout(1000)
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived clearing the pickers"
        await page.click("#intervention-run_bbn")
        await page.wait_for_function(
            "() => (document.getElementById('intervention-bbn_summary')?.innerText || '')"
            ".includes('causal paths')", timeout=60000)
        cleared_text = (await page.inner_text("#intervention-bbn_summary")).strip()
        assert "2 causal paths from D001 to GB01" in cleared_text, \
            f"unexpected summary after clearing evidence: {cleared_text!r}"
        print(f"intervention bbn evidence: OK ({ev_text[:80]!r})")
        # Changing the direction invalidates the result.
        await page.click("#intervention-bbn_direction input[value='diagnostic']")
        for _ in range(20):
            await page.wait_for_timeout(500)
            if "not computed" in (await page.inner_text("#intervention-bbn_summary")):
                break
        assert "not computed" in (await page.inner_text("#intervention-bbn_summary")), \
            "stale BBN result survived a direction change"
        print(f"intervention bbn: OK ({bbn_text[:80]!r})")
        print("\nintervention e2e assertions pass")
        await browser.close()


asyncio.run(main())

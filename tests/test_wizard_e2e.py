"""E2E for the AI-ISA Wizard module (SP1).

Six cases:
  1. Empty project — full 12-step run, asserts elements written + Finish deactivates.
  2. Non-empty project — modal Cancel preserves state.
  3. Non-empty project — modal Replace clears isa_data, preserves metadata.
  4. Mid-wizard nav and resume.
  5. Back preserves writes.
  6. Validation failure on freeform step.

Boot the app on port 8000, then run this script.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright


def _row(target: str, i: int) -> str:
    """Selector of a freeform row input (K1). Row ids carry a per-visit
    generation (`entry_{gen}_{target}_{i}`), so tests address rows through
    the stable `data-row` hook inside the step's namespaced container."""
    return f'#wizard-freeform_{target}_container [data-row="{target}_{i}"]'


async def _fill_row(page, target: str, i: int, text: str) -> None:
    """Fill a row and blur it: the blur fires `change`, which Shiny's text
    binding sends at once (typing alone is debounced), so the server has
    the value before the next click."""
    sel = _row(target, i)
    await page.fill(sel, text)
    await page.press(sel, "Tab")


async def _open_wizard(page):
    await page.wait_for_selector("#sespy_nav_wizard", timeout=60000)
    await page.click("#sespy_nav_wizard")
    await page.wait_for_timeout(1500)


async def _start_wizard_empty_via_replace(page):
    """Reset the page, then drive the wizard from boot state through
    Start → modal → Replace. End state: wizard active at step 0, with
    `isa_data` cleared to `IsaData()`.

    The page reload is the cleanest way to guarantee a fresh
    `wizard_active=False` baseline regardless of what previous cases
    left in session reactives — there is no UI affordance to
    deactivate the wizard except by clicking Finish on step 11, which
    is impractical to wire up just to reset between cases.

    Why not click `#new_project` instead of going through Replace?
    Because `#new_project` in `project_io.py` is wired to `_on_new`
    which calls `Project.from_isa(load_sample(SAMPLE))` — it RELOADS
    the sample, it does NOT produce an empty project. Start would
    still see a non-empty project and open the modal anyway. The
    modal-Replace flow is the only path to a truly empty wizard
    state, so we exercise it as the default empty-start helper.
    """
    await page.goto("http://127.0.0.1:8000", wait_until="networkidle")
    await page.wait_for_selector("#sespy_nav_wizard", timeout=60000)
    await page.click("#sespy_nav_wizard")
    await page.wait_for_timeout(1500)
    await page.click("#wizard-wizard_start")
    await page.wait_for_timeout(800)
    await page.click("#wizard-wizard_replace")
    await page.wait_for_timeout(1500)


_KB_NAMES = {"drivers": "Food security", "activities": "Commercial fishing",
             "pressures": "Overfishing", "states": "Fish stock decline",
             "impacts": "Reduced fish provisioning", "welfare": "Income",
             "responses": "Fishing quotas"}


async def _drive_to_step_11(page):
    """Reusable: drive the wizard from boot through step-10 → Next →
    step 11. Mirrors the navigation portion of case_full_run; copy-adapted
    from the exact `Shiny.setInputValue` / click sequence there.
    Pre-condition: app running on http://127.0.0.1:8000.
    End state: wizard_step == 11; SP3 table rendered; ready for SP4 button click.
    """
    await _start_wizard_empty_via_replace(page)
    # Steps 0-10: pick a value, click Next (mirrors case_full_run verbatim).
    for step in range(11):
        if step == 0:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_regional_sea', 'baltic',"
                " {priority: 'event'})"
            )
        elif step == 1:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_ecosystem_type', 'Open coast',"
                " {priority: 'event'})"
            )
        elif step in (2, 3):
            target = "countries" if step == 2 else "main_issue"
            value_js = "['LT']" if step == 2 else "['Eutrophication']"
            await page.evaluate(
                f"() => Shiny.setInputValue('wizard-answer_{target}', {value_js},"
                " {priority: 'event'})"
            )
        else:
            target = ["drivers", "activities", "pressures", "states", "impacts", "welfare", "responses"][step - 4]
            # K1b: names the R connection knowledge base matches, so the
            # R-matched scorer yields rule-based rows at step 11.
            await _fill_row(page, target, 0, _KB_NAMES[target])
        await page.wait_for_timeout(300)
        await page.click("#wizard-wizard_next")
        await page.wait_for_timeout(500)
    # End state: wizard is now on step 11 (SP3 table rendered).


async def case_full_run(page):
    print("\n=== case 1: empty project full 12-step run ===")
    # _start_wizard_empty_via_replace navigates and reloads; no need to
    # call _open_wizard separately.
    await _start_wizard_empty_via_replace(page)
    # Steps 0-10: pick a value, click Next.
    for step in range(11):
        # For choice_one and choice_many, set the answer via JS.
        if step == 0:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_regional_sea', 'baltic',"
                " {priority: 'event'})"
            )
        elif step == 1:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_ecosystem_type', 'Open coast',"
                " {priority: 'event'})"
            )
        elif step in (2, 3):
            target = "countries" if step == 2 else "main_issue"
            value_js = "['LT']" if step == 2 else "['Eutrophication']"
            await page.evaluate(
                f"() => Shiny.setInputValue('wizard-answer_{target}', {value_js},"
                " {priority: 'event'})"
            )
        else:
            target = ["drivers","activities","pressures","states","impacts","welfare","responses"][step-4]
            await _fill_row(page, target, 0, f"E2E {target} sample")
        await page.wait_for_timeout(300)
        await page.click("#wizard-wizard_next")
        await page.wait_for_timeout(500)
    # Step 11: click Finish.
    await page.click("#wizard-wizard_finish")
    await page.wait_for_timeout(1500)
    # Assert: Start button is back in the DOM (wizard_active=False causes
    # `wizard_step_render` to re-render the inactive view, which contains
    # the Start button). Under the conditional-render architecture the
    # button is *absent* from the DOM while the wizard is active, so we
    # check `!== null` rather than CSS visibility.
    present = await page.evaluate(
        "() => document.getElementById('wizard-wizard_start') !== null"
    )
    assert present, "Start button should be present in DOM after Finish"
    # Feedback #18: after Finish the wizard shows the completion panel (not
    # the fresh-start screen) and its buttons open the pages that show the
    # SES. Edit Data is reached below through the panel's own button.
    panel = await page.evaluate(
        "() => (document.querySelector('#wizard-wizard_step_render .wizard-complete')"
        " || {}).innerText || ''"
    )
    assert "Your SES is ready" in panel and "7 elements" in panel, panel
    assert "Click Start Wizard" not in panel, panel

    # Also assert the 7 freeform-step elements were actually persisted to
    # project_data.isa_data.elements. Without this check, a Finish that
    # silently dropped all writes would still pass the deactivated-state
    # check above. Navigate to Edit Data and look for the labels we
    # entered ("E2E drivers sample", "E2E activities sample", etc.).
    await page.click("#wizard-wizard_step_render .wizard-complete button:has-text('Edit Data')")
    expected_labels = [
        "E2E drivers sample", "E2E activities sample", "E2E pressures sample",
        "E2E states sample", "E2E impacts sample", "E2E welfare sample",
        "E2E responses sample",
    ]
    # elements_table is a SUSPENDED output: its first render, payload and
    # client-side grid mount all start at the nav click above, so a bare sleep
    # can read an unmounted grid ('' -> every label "missing") and report a
    # dropped-writes regression that did not happen. Poll, keeping the
    # original assertion and its diagnostic.
    cells_text = ""
    missing = list(expected_labels)
    for _ in range(120):  # 60 s budget
        cells_text = await page.evaluate(
            "() => Array.from(document.querySelectorAll("
            "'#entry-elements_table table tbody tr td')).map(c => c.textContent).join('|')"
        )
        missing = [lbl for lbl in expected_labels if lbl not in cells_text]
        if not missing:
            break
        await page.wait_for_timeout(500)
    assert not missing, f"missing element labels in elements_table: {missing}"
    print("  ok (wizard deactivated, 7 elements persisted)")


async def case_modal_cancel(page):
    print("\n=== case 2: non-empty project modal Cancel ===")
    # Load Coastal Tourism SES so project is non-empty.
    await page.click("#sespy_nav_templates")
    # templates_list is a suspended @render.ui whose first render starts at
    # this nav click (navset_hidden pane; shiny suspend_when_hidden=True).
    # Without a wait, cards == [] and cards.index() raises
    # ValueError("'Coastal Tourism SES' is not in list") — a crash, not a test
    # failure. The whole list arrives as one @render.ui payload, so the first
    # heading appearing means every card is present.
    await page.wait_for_selector("#templates-templates_list h5", timeout=60000)
    cards = await page.evaluate(
        "() => Array.from(document.querySelectorAll('#templates-templates_list h5'))"
        ".map(e => e.textContent.trim())"
    )
    idx = cards.index("Coastal Tourism SES")
    # The h5s render before Shiny binds the buttons; an unbound click is lost.
    await page.wait_for_selector(f"#templates-load_template_{idx}.shiny-bound-input", timeout=15000)
    await page.click(f"#templates-load_template_{idx}")
    await page.wait_for_timeout(2500)
    # Open wizard, click Start — modal opens.
    await _open_wizard(page)
    await page.click("#wizard-wizard_start")
    await page.wait_for_timeout(800)
    # Modal Cancel.
    await page.click("#wizard-wizard_cancel_modal")
    # `_on_modal_cancel` (sespy_app/modules/ai_isa_wizard.py:477-481) does nothing
    # but `ui.modal_remove()` -- wizard_active stays False by construction
    # (`_on_start`'s non-empty branch, :430-449, only calls `ui.modal_show`),
    # so the Start-button check below is TRUE before this click as well and
    # proves nothing about Cancel. The modal going away is the only
    # observable effect, so assert it. Same idiom as
    # tests/test_topbar_e2e.py:71, but scoped to the wizard's own Cancel
    # button: wait_for_selector resolves on the first DOM-order match, and
    # every panel shares one DOM, so a bare `.modal` would only prove that
    # *a* modal is gone. `state="hidden"` (not "detached") covers both the
    # Bootstrap display:none phase and the wrapper detach.
    await page.wait_for_selector(
        "#wizard-wizard_cancel_modal", state="hidden", timeout=10000
    )
    await page.wait_for_timeout(800)
    # Assert: modal closed, wizard still inactive (Start button still in DOM).
    # Cancel does not flip `wizard_active`, so the inactive view never
    # re-rendered — but check DOM presence not CSS visibility, since the
    # active view would *remove* the button entirely.
    present = await page.evaluate(
        "() => document.getElementById('wizard-wizard_start') !== null"
    )
    assert present, "Start button should still be present after Cancel"
    print("  ok")


async def case_modal_replace(page):
    print("\n=== case 3: non-empty project modal Replace ===")
    # Load Coastal Tourism (sorted-first template) by name lookup, mirroring
    # case 2's pattern — robust if a future template sorts before it.
    await page.click("#sespy_nav_templates")
    # Same session as case 2 (no reload since line 47), so the cards are
    # already in the hidden pane's DOM and templates() is a cached
    # reactive.calc. The default state="visible" is what matters here: it
    # blocks until the nav round-trip actually re-activates the Templates
    # pane, so the following evaluate can't read [] and crash in
    # cards.index().
    await page.wait_for_selector("#templates-templates_list h5", timeout=60000)
    cards = await page.evaluate(
        "() => Array.from(document.querySelectorAll('#templates-templates_list h5'))"
        ".map(e => e.textContent.trim())"
    )
    idx = cards.index("Coastal Tourism SES")
    await page.wait_for_selector(f"#templates-load_template_{idx}.shiny-bound-input", timeout=15000)
    await page.click(f"#templates-load_template_{idx}")
    await page.wait_for_timeout(2500)
    await _open_wizard(page)
    await page.click("#wizard-wizard_start")
    await page.wait_for_timeout(800)
    # Modal "Yes, start over" (wizard_replace).
    await page.click("#wizard-wizard_replace")
    await page.wait_for_timeout(1500)
    # Assert: wizard now active. Query the active pill (bg-primary class)
    # to verify which step is current — the breadcrumb renders all 12 pills
    # regardless of current step, so plain text-contains checks would be
    # vacuously true.
    active_pill = await page.evaluate(
        "() => document.querySelector('#wizard-wizard_breadcrumb .bg-primary')"
        "?.textContent?.trim() || ''"
    )
    assert active_pill.startswith("1."), (
        f"active pill should be '1. ...' for step 0, got {active_pill!r}"
    )
    # Assert: isa_data was actually cleared by Replace. Navigate to Edit
    # Data and verify the elements table is in its empty state. Without
    # this, the active-pill assertion alone passes even if Replace forgot
    # to wipe isa_data — the bug it's MEANT to catch (silent metadata-vs-
    # isa-data confusion was a recurring concern across review rounds).
    #
    # Note on the row-count quirk: `elements_table` in `isa_data_entry.py`
    # falls back to a single placeholder row of empty-string cells when
    # `isa_data.elements` is empty (`pd.DataFrame(rows or [{"id":"",...}])`).
    # So an "empty" table actually has 1 row in the DOM whose cells are
    # all blank. Assert on the joined cell text being empty rather than
    # raw row count, which is what actually distinguishes empty isa_data
    # from leftover Coastal Tourism elements.
    await page.click("#sespy_nav_entry")
    # elements_table is a SUSPENDED output in a hidden pane: it is not
    # recomputed while Edit Data is hidden, so right after the nav click the
    # grid still holds case 2's Coastal Tourism rows — a bare sleep can read
    # that stale content and report "Replace did not clear isa_data" when it
    # did. And an unmounted grid yields '' , which passes the cleared-check
    # vacuously. Poll until the resumed render lands. The empty state still
    # mounts ONE placeholder row of 3 blank <td> (isa_data_entry.py:153), so
    # cell_text != '' is the mount signal in both the cleared and the
    # not-cleared case.
    cell_text = ""
    for _ in range(120):  # 60 s budget
        cell_text = await page.evaluate(
            "() => Array.from(document.querySelectorAll("
            "'#entry-elements_table table tbody tr td'))"
            ".map(c => c.textContent.trim()).join('|')"
        )
        if cell_text != "" and cell_text.replace("|", "") == "":
            break
        await page.wait_for_timeout(500)
    assert cell_text != "", (
        "elements_table never mounted — cannot judge whether Replace cleared "
        "isa_data"
    )
    assert cell_text.replace("|", "") == "", (
        f"isa_data not cleared by Replace — elements table cells: "
        f"{cell_text!r}"
    )
    # Navigate back to wizard so case 4's helper finds the wizard nav
    # consistently (no cleanup work needed since helper does page.goto).
    print(f"  ok (active pill: {active_pill[:50]}, elements cleared)")


async def case_mid_nav_resume(page):
    print("\n=== case 4: mid-wizard nav and resume ===")
    # Helper reloads to get a fresh `wizard_active=False` baseline,
    # then Start → modal → Replace into an empty active wizard.
    await _start_wizard_empty_via_replace(page)
    # Advance to step 3.
    for step in range(3):
        if step == 0:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_regional_sea', 'baltic', {priority: 'event'})"
            )
        elif step == 1:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_ecosystem_type', 'Open coast', {priority: 'event'})"
            )
        elif step == 2:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_countries', ['LT'], {priority: 'event'})"
            )
        await page.wait_for_timeout(300)
        await page.click("#wizard-wizard_next")
        await page.wait_for_timeout(500)
    # Navigate away to CLD.
    await page.click("#sespy_nav_cld")
    await page.wait_for_timeout(1000)
    # Navigate back.
    await page.click("#sespy_nav_wizard")
    await page.wait_for_timeout(1500)
    # Assert active pill is "4. ..." (1-based label for step index 3).
    active_pill = await page.evaluate(
        "() => document.querySelector('#wizard-wizard_breadcrumb .bg-primary')"
        "?.textContent?.trim() || ''"
    )
    assert active_pill.startswith("4."), (
        f"active pill should be '4. ...' for step 3, got {active_pill!r}"
    )
    print(f"  ok (active: {active_pill[:50]})")


async def case_back_preserves(page):
    print("\n=== case 5: Back preserves writes ===")
    # Continue from case 4's state — wizard is on step 3 (main_issue).
    # First advance through step 3 so we land on step 4 (drivers).
    await page.evaluate(
        "() => Shiny.setInputValue('wizard-answer_main_issue', ['Eutrophication'],"
        " {priority: 'event'})"
    )
    await page.wait_for_timeout(300)
    await page.click("#wizard-wizard_next")
    await page.wait_for_timeout(500)
    # Now on step 4 (drivers, freeform_multiple). Click Add to expand to a
    # second row, fill BOTH entries, then click Next. Per spec §5 case 5,
    # using 2 entries verifies that BOTH slots pre-populate on re-entry —
    # 1 entry can't distinguish "row[0] preserved" from "everything reset
    # because n_rows=1 by default".
    await page.click("#wizard-add_drivers")
    # Add re-renders the rows; filling before the second row exists could
    # land row 0's text in an element the re-render then replaces.
    await page.wait_for_selector(_row("drivers", 1), timeout=30000)
    await _fill_row(page, "drivers", 0, "Tourism demand")
    await _fill_row(page, "drivers", 1, "Fishing pressure")
    await page.wait_for_timeout(300)
    await page.click("#wizard-wizard_next")
    await page.wait_for_timeout(500)
    # Now on step 5. Click Back to return to step 4.
    await page.click("#wizard-wizard_back")
    await page.wait_for_timeout(800)
    # Step 4 renders as active pill "5. Drivers".
    active_pill = await page.evaluate(
        "() => document.querySelector('#wizard-wizard_breadcrumb .bg-primary')"
        "?.textContent?.trim() || ''"
    )
    assert active_pill.startswith("5."), (
        f"active pill should be '5. ...' for step index 4, got {active_pill!r}"
    )
    # Both rows must pre-populate from saved answers.
    val0 = await page.evaluate(
        "(sel) => document.querySelector(sel)?.value", _row("drivers", 0)
    )
    val1 = await page.evaluate(
        "(sel) => document.querySelector(sel)?.value", _row("drivers", 1)
    )
    assert val0 == "Tourism demand", f"row 0 lost: {val0!r}"
    assert val1 == "Fishing pressure", f"row 1 lost: {val1!r}"
    print(f"  ok (both entries preserved: {val0!r}, {val1!r})")


async def case_validation_failure(page):
    print("\n=== case 6: validation failure on freeform step ===")
    # Helper reloads to deactivate any prior wizard state, then Start
    # → modal → Replace into a fresh empty active wizard at step 0.
    await _start_wizard_empty_via_replace(page)
    for step in range(4):
        if step == 0:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_regional_sea', 'baltic', {priority: 'event'})"
            )
        elif step == 1:
            await page.evaluate(
                "() => Shiny.setInputValue('wizard-answer_ecosystem_type', 'Open coast', {priority: 'event'})"
            )
        elif step in (2, 3):
            target = "countries" if step == 2 else "main_issue"
            value_js = "['LT']" if step == 2 else "['Eutrophication']"
            await page.evaluate(
                f"() => Shiny.setInputValue('wizard-answer_{target}', {value_js},"
                " {priority: 'event'})"
            )
        await page.wait_for_timeout(300)
        await page.click("#wizard-wizard_next")
        await page.wait_for_timeout(500)
    # On step 4 with empty driver — click Next.
    await _fill_row(page, "drivers", 0, "   ")  # whitespace-only
    await page.click("#wizard-wizard_next")
    # Match the validation toast's OWN text. Counting .shiny-notification is
    # vacuous: test_autosave_e2e sorts first and leaves an autosave file, so
    # project_io._offer_recovery (project_io.py:172-183) shows a persistent
    # (duration=None) "Recovered work from your last session." banner in every
    # session started by _start_wizard_empty_via_replace's page.goto — the count
    # is >= 1 whether or not validation ever fired. Wait HERE, right after the
    # Next click: this toast carries duration=3 and auto-dismisses.
    await page.wait_for_function(
        "() => Array.from(document.querySelectorAll("
        "  '#shiny-notification-panel .shiny-notification'"
        ")).some(n => (n.textContent || '').includes("
        "  'Please provide at least one valid entry before continuing.'))",
        timeout=30000,
    )
    # Then settle before reading the breadcrumb. Do NOT delete this as
    # "redundant with the wait above": ui.notification_show uses
    # session._send_message_sync, so the toast goes out on its own websocket
    # frame DURING the effect, before the output flush that would re-render
    # #wizard-wizard_breadcrumb. _on_next advances the step at
    # ai_isa_wizard.py:668, inside that same effect — so if the validation
    # `return` (ai_isa_wizard.py:557) ever went missing, the toast would arrive
    # first and an un-settled pill read would see the stale "5." and pass.
    await page.wait_for_timeout(1000)
    # Validation failed → still on step 4, active pill is "5. Drivers".
    active_pill = await page.evaluate(
        "() => document.querySelector('#wizard-wizard_breadcrumb .bg-primary')"
        "?.textContent?.trim() || ''"
    )
    assert active_pill.startswith("5."), (
        f"should still be on step 4 (pill '5. ...'), got {active_pill!r}"
    )
    print("  ok (validation triggered, step did not advance)")


async def case_claude_button_not_rendered_without_env_key(page):
    """No ANTHROPIC_API_KEY → no button at step 11.
    Pre-condition: launch app WITHOUT setting ANTHROPIC_API_KEY."""
    print("\n=== case 7: Claude button hidden without env key ===")
    await _drive_to_step_11(page)
    # Anchor the negative assertion: query_selector does not auto-wait, so
    # without proof that the step-11 view actually rendered this passes even
    # if the drive stalled on step 10. wizard_finish is rendered ONLY when
    # step_idx == 11 (ai_isa_wizard.py:1032-1035), by the very same
    # wizard_step_render output that would carry the Generate button — so its
    # presence proves the step-11 render landed and the Generate button's
    # absence is a real observation.
    await page.wait_for_selector("#wizard-wizard_finish", timeout=60000)
    button = await page.query_selector("#wizard-wizard_claude_generate")
    assert button is None, "expected no button without ANTHROPIC_API_KEY"


def _sugg(i: int, inner: str = "", table: str = "sp3") -> str:
    """A suggestion row by its stable hook (its input ids carry the number of
    the suggestion set)."""
    return f'tr.wiz-sugg[data-row="{table}_{i}"] {inner}'.strip()


async def _shown(page, i: int) -> dict:
    """What a suggestion row shows, plus its data-* attributes."""
    return await page.evaluate(
        "(s) => { const r = document.querySelector(s);"
        " const q = c => r.querySelector(c);"
        " return {src: q('.wiz-src').textContent, tgt: q('.wiz-tgt').textContent,"
        " glyph: q('.wiz-pol-label').textContent, rat: q('.wiz-rat').textContent,"
        " sign: q('.wiz-pol select').value, swap: q('.wiz-swap input').checked,"
        " accept: q('.wiz-accept input').checked,"
        " from: (q('.sespy-sign-source') || {textContent: ''}).textContent,"
        " marked: r.classList.contains('wiz-needs-sign'), data: {...r.dataset}}; }",
        _sugg(i))


async def _first_row(page, *, signed: bool) -> int:
    """Index of the first rule-based row with (or without) an evidenced sign."""
    await page.wait_for_selector(_sugg(0, ".wiz-pol select.shiny-bound-input"), timeout=60000)
    pols = await page.evaluate(
        "() => Array.from(document.querySelectorAll('tr.wiz-sugg'), r => r.dataset.pol)")
    return next(i for i, p in enumerate(pols) if bool(p) is signed)


async def _finish_and_count(page) -> str:
    await page.click("#wizard-wizard_finish")
    await page.wait_for_selector("#wizard-wizard_step_render .wizard-complete", timeout=30000)
    return await page.evaluate(
        "() => document.querySelector('#wizard-wizard_step_render .wizard-complete').innerText")


async def case_sign_pick_back_finish(page):
    """#41: Finish needs a sign on every accepted row, and Back keeps picks."""
    print("\n=== case 9: Finish needs a sign; a pick survives Back and Next ===")
    await _drive_to_step_11(page)
    i = await _first_row(page, signed=False)
    row = await _shown(page, i)
    assert (row["sign"], row["glyph"], row["from"]) == ("", "", ""), row
    assert row["rat"] == f"{row['data']['fromLabel']} affects {row['data']['toLabel']}", row
    await page.click(_sugg(i, ".wiz-accept input"))
    await page.click("#wizard-wizard_finish")
    await page.wait_for_function(
        "() => Array.from(document.querySelectorAll("
        "'#shiny-notification-panel .shiny-notification'))"
        ".some(n => n.textContent.includes('1 connections need a sign'))", timeout=30000)
    await page.wait_for_selector(_sugg(i) + ".wiz-needs-sign", timeout=10000)
    assert await page.query_selector("#wizard-wizard_finish"), "Finish left the review step"

    await page.select_option(_sugg(i, ".wiz-pol select"), "-")
    picked = await _shown(page, i)
    wanted = f"{row['data']['fromLabel']} {row['data']['vneg']} {row['data']['toLabel']}"
    assert (picked["glyph"], picked["rat"], picked["marked"]) == ("\u2212", wanted, False), picked
    await page.click("#wizard-wizard_back")
    await page.wait_for_selector(_row("responses", 0), timeout=30000)
    await page.click("#wizard-wizard_next")
    await page.wait_for_selector(_sugg(i, ".wiz-pol select.shiny-bound-input"), timeout=30000)
    after = await _shown(page, i)
    keys = ("src", "tgt", "sign", "glyph", "rat", "accept", "swap")
    assert {k: after[k] for k in keys} == {k: picked[k] for k in keys}, (picked, after)
    assert after["sign"] == "-" and after["accept"], after
    panel = await _finish_and_count(page)
    assert "1 connections" in panel, panel
    print("  ok (refused without a sign; pick kept over Back/Next; 1 connection saved)")


async def case_review_flip_and_reverse(page):
    """Feedback #17 and #41: a suggestion's sign picker and reverse control
    update the row in the browser (delegated JS in ai_isa_wizard_ui) and
    Finish saves the edited connection."""
    print("\n=== case 8: review step — reverse a suggestion and pick its sign ===")
    await _drive_to_step_11(page)
    i = await _first_row(page, signed=True)
    row = await _shown(page, i)
    d = row["data"]
    assert row["sign"] == d["pol"] and row["from"].startswith("from: "), row
    # Reversing an evidenced row clears its sign and its citation.
    await page.click(_sugg(i, ".wiz-swap input"))
    rev = await _shown(page, i)
    assert (rev["src"], rev["tgt"]) == (d["toId"], d["fromId"]), rev
    assert (rev["sign"], rev["glyph"], rev["from"]) == ("", "", ""), rev
    assert rev["rat"] == f"{d['toLabel']} affects {d['fromLabel']}", rev
    # The evidence's sign, picked again, is the user's choice: no citation.
    await page.select_option(_sugg(i, ".wiz-pol select"), d["pol"])
    rev = await _shown(page, i)
    verb = d["vpos"] if d["pol"] == "+" else d["vneg"]
    assert rev["glyph"] == ("+" if d["pol"] == "+" else "\u2212") and rev["from"] == "", rev
    assert rev["rat"] == f"{d['toLabel']} {verb} {d['fromLabel']}", rev
    await page.click(_sugg(i, ".wiz-accept input"))
    panel = await _finish_and_count(page)
    assert "1 connections" in panel, panel
    print("  ok (row updated in the browser; Finish saved 1 connection)")


async def case_claude_consent_modal_shows_and_dismisses_via_cancel(page):
    """First click on Generate shows consent modal; Cancel dismisses it.
    Pre-condition: launch app with ANTHROPIC_API_KEY=test-fake-key."""
    print("\n=== case 8: Claude consent modal show + Cancel ===")
    await _drive_to_step_11(page)
    # Verify button is visible (env key was set at app launch).
    await page.wait_for_selector("#wizard-wizard_claude_generate", timeout=5000)
    # Click → consent modal appears.
    await page.click("#wizard-wizard_claude_generate")
    await page.wait_for_selector("text=Send your project to Anthropic?", timeout=5000)
    # Cancel → modal closes (Bootstrap leaves nodes in DOM with display:none;
    # use state="hidden", not state="detached").
    await page.click("#wizard-wizard_claude_consent_cancel")
    await page.wait_for_selector("text=Send your project to Anthropic?",
                                  state="hidden", timeout=5000)
    # Click button again → modal re-appears (consent did not persist on decline).
    await page.click("#wizard-wizard_claude_generate")
    await page.wait_for_selector("text=Send your project to Anthropic?", timeout=5000)
    # Cleanup: dismiss modal so subsequent cases start clean.
    await page.click("#wizard-wizard_claude_consent_cancel")


async def case_claude_consent_then_confirm_yields_auth_error(page):
    """Click Generate → Confirm with the fake API key → backend raises
    AuthenticationError → toast shows 'Claude API: invalid API key.
    Used rule-based scoring.' SP3 table remains visible.
    Pre-condition: launch app with ANTHROPIC_API_KEY=test-fake-key."""
    print("\n=== case 9: Claude consent + Confirm → auth-error toast ===")
    await _drive_to_step_11(page)
    await page.click("#wizard-wizard_claude_generate")
    await page.wait_for_selector("text=Send your project to Anthropic?", timeout=5000)
    await page.click("#wizard-wizard_claude_consent_confirm")
    # Wait for the auth error toast (the real backend will reject the fake key).
    # The exact toast text comes from wizard.claude_error_auth.
    await page.wait_for_selector("text=Claude API: invalid API key",
                                  timeout=15000)
    # SP3 table still visible (side-by-side fallback semantics).
    await page.wait_for_selector(_sugg(0, ".wiz-accept input"), timeout=2000)


async def case_back_from_step_11_dismisses_consent_modal(page):
    """Open modal, click Back without dismissing; modal goes away.
    Pre-condition: launch app with ANTHROPIC_API_KEY=test-fake-key.

    Note on the click: Bootstrap renders a .modal-backdrop overlay that
    intercepts pointer events to elements behind the modal. Playwright's
    default page.click() runs an actionability check (waits for the
    target to receive pointer events) that fails with the backdrop
    blocking. Use force=True to dispatch the click programmatically
    (bypasses backdrop), OR fall back to JS-evaluation if force=True is
    insufficient. For modal close-state assertion, use state="hidden"
    rather than state="detached" — Bootstrap modals stay in the DOM
    with display:none after close, not removed.
    """
    print("\n=== case 10: Back-from-11 dismisses consent modal ===")
    await _drive_to_step_11(page)
    await page.click("#wizard-wizard_claude_generate")
    await page.wait_for_selector("text=Send your project to Anthropic?", timeout=5000)
    # The Bootstrap .modal-backdrop overlay intercepts real pointer events to
    # the Back button behind it — even page.click(..., force=True) lands on the
    # backdrop, so the Back handler never fires. Dispatch a programmatic DOM
    # click directly on the element (no hit-testing), which Shiny's action
    # button still registers, incrementing wizard_back so _on_back runs and
    # calls ui.modal_remove().
    await page.eval_on_selector("#wizard-wizard_back", "el => el.click()")
    # Use 'hidden' (display:none) rather than 'detached' (removed from DOM).
    await page.wait_for_selector("text=Send your project to Anthropic?",
                                  state="hidden", timeout=5000)


# === Two-mode entry points ===
#
# The SP4 cases require different app-launch conditions:
#   --mode=no-key  : app launched WITHOUT ANTHROPIC_API_KEY
#                    Runs the original 6 cases + case 7 (button hidden check).
#   --mode=fake-key: app launched WITH ANTHROPIC_API_KEY=test-fake-key
#                    Runs cases 8-10 (consent/modal flow + auth-error toast).
#   (default / no --mode arg): original 6 cases only — preserves existing
#                    behavior for anyone running the script without arguments.
#
# Controller invocations:
#   Pass 1:  micromamba run -n shiny python tests/test_wizard_e2e.py --mode=no-key
#   Pass 2:  micromamba run -n shiny python tests/test_wizard_e2e.py --mode=fake-key


async def main_no_key():
    """Original 6 cases + case 7 (button not rendered without ANTHROPIC_API_KEY).
    Launch the app WITHOUT setting ANTHROPIC_API_KEY before running."""
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")

        await case_full_run(page)
        await case_modal_cancel(page)
        await case_modal_replace(page)
        await case_mid_nav_resume(page)
        await case_back_preserves(page)
        await case_validation_failure(page)
        await case_claude_button_not_rendered_without_env_key(page)
        await case_review_flip_and_reverse(page)
        await case_sign_pick_back_finish(page)

        await page.screenshot(path="tests/screenshots/wizard_e2e.png")
        print("\nwizard e2e: 9 cases passed (no-key mode)")
        await browser.close()


async def main_fake_key():
    """Cases 8-10: consent/modal flow + auth-error toast.
    Launch the app WITH ANTHROPIC_API_KEY=test-fake-key before running."""
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")

        await case_claude_consent_modal_shows_and_dismisses_via_cancel(page)
        await case_claude_consent_then_confirm_yields_auth_error(page)
        await case_back_from_step_11_dismisses_consent_modal(page)

        await page.screenshot(path="tests/screenshots/wizard_e2e_sp4.png")
        print("\nwizard e2e: 3 SP4 cases passed (fake-key mode)")
        await browser.close()


async def main():
    """Default: original 6 cases only. Preserves existing behavior."""
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")

        await case_full_run(page)
        await case_modal_cancel(page)
        await case_modal_replace(page)
        await case_mid_nav_resume(page)
        await case_back_preserves(page)
        await case_validation_failure(page)

        await page.screenshot(path="tests/screenshots/wizard_e2e.png")
        print("\nwizard e2e: 6 cases passed")
        await browser.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Wizard e2e test runner")
    parser.add_argument(
        "--mode",
        choices=["no-key", "fake-key"],
        default=None,
        help=(
            "no-key: run original 6 cases + case 7 (app launched without ANTHROPIC_API_KEY); "
            "fake-key: run cases 8-10 (app launched with ANTHROPIC_API_KEY=test-fake-key); "
            "omit to run original 6 cases only (default/legacy behavior)."
        ),
    )
    args = parser.parse_args()

    if args.mode == "no-key":
        asyncio.run(main_no_key())
    elif args.mode == "fake-key":
        asyncio.run(main_fake_key())
    else:
        asyncio.run(main())


# === Deferred cases (require in-process Shiny test infrastructure) ===
#
# The following 3 SP4 e2e cases require ability to inject specific
# `ValidationOutcome` responses into a running Shiny app — which is not
# currently possible with the existing standalone-script + cross-process
# pattern. They are documented here as TODOs for a future SP that adds
# in-process test harness (per spec §11 open questions):
#
# 1. case_claude_consent_then_generate_renders_sp4_table
#    Confirm clicked → SP4 table renders with hardcoded suggestions.
#    Requires: stub `claude_backend.suggest_connections` in app process.
#
# 2. case_observer_failed_status_disables_retry_after
#    RateLimitError with retry_after=30 → button shows
#    "Rate limited — retry in 30 s" and is disabled.
#    Requires: inject RateLimitError from app process.
#
# 3. case_drop_counts_badge_renders_when_validation_drops
#    Specific raw_count > suggestions count → "Showing 3 of 5" badge.
#    Requires: inject ValidationOutcome with specific drop counts.
#
# Until in-process testing exists, these contracts are pinned by the
# unit tests in tests/test_claude_backend.py (orchestrator + observer
# behavior) plus manual smoke tests during release verification.

"""E2E for Rate Connections (QSEM-C2): add a stakeholder, rate a connection,
assert the connection row reflects the new rating (#ratings -> 1, mine -> check)."""
import asyncio

from playwright.async_api import async_playwright

# Verified DataGrid selection idiom (test_stakeholders_e2e.py): click a TD cell,
# not the TR — only a TD click sets aria-selected and propagates to cell_selection.
RATE_ROW = "#rate-connections_table table tbody tr:first-child td:first-child"


async def _set_select(page, el_id: str, value: str):
    """Drive a Shiny <select> via el.value + change event (repo's proven pattern,
    test_stakeholders_e2e.py)."""
    await page.evaluate(
        """([id, v]) => { const el = document.getElementById(id);
          if (el) { el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); } }""",
        [el_id, value],
    )


def _row(n: int) -> str:
    return f"#rate-connections_table table tbody tr:nth-child({n}) td"


async def _mine(page, n: int) -> list[str]:
    """Row n's "#ratings" and "mine" cells."""
    cells = await page.locator(_row(n)).all_text_contents()
    return [c.strip() for c in cells[6:8]]


async def _wait_sign(page, value: str):
    """The editor's picker reads `value`, and so does the server's input."""
    state = None
    for _ in range(30):
        state = await page.evaluate(
            """() => { const s = document.getElementById('rate-ed_polarity');
              return [s && s.value, Shiny.shinyapp.$inputValues['rate-ed_polarity']]; }""")
        if state == [value, value]:
            return
        await page.wait_for_timeout(500)
    raise AssertionError(f"picker [shown, sent] should be {value!r}: {state}")


async def _open_row(page, n: int):
    """Click row n and wait for ITS editor: the previous row's editor stays up
    until the server answers, and a pick made there is lost."""
    await page.evaluate("document.getElementById('rate-ed_polarity').dataset.old = '1'")
    await page.click(_row(n) + ":first-child")
    await page.wait_for_selector("#rate-ed_polarity:not([data-old])", timeout=15000)


async def _save_refused(page, n: int):
    """Save says a sign is needed and row n stays unrated."""
    toast = page.locator(".shiny-notification", has_text="Choose a sign before saving")
    for _ in range(await toast.count()):
        await toast.first.locator(".shiny-notification-close").click()
        await page.wait_for_timeout(500)
    assert await toast.count() == 0
    await page.click("#rate-save_rating")
    await toast.first.wait_for(timeout=15000)
    await page.wait_for_timeout(500)
    assert await _mine(page, n) == ["0", "—"], await _mine(page, n)


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")
        await page.wait_for_timeout(1500)

        # 1. Add one stakeholder (pattern from tests/test_stakeholders_e2e.py:95-97).
        # The nav is a @render.ui output: it does not exist until the
        # session's first flush (32 s on an idle machine, more under
        # load). Without this the click falls back to Playwright's 30 s
        # default and races startup.
        await page.wait_for_selector("#sespy_nav_stakeholders", timeout=60000)
        await page.click("#sespy_nav_stakeholders")
        await page.wait_for_selector("#stakeholders-sh_name", timeout=30000)
        await page.fill("#stakeholders-sh_name", "Port Authority")
        await _set_select(page, "stakeholders-sh_type", "government")  # REQUIRED: save guard rejects blank type
        await page.click("#stakeholders-save_stakeholder")
        await page.wait_for_timeout(1000)

        # 2. Go to Rate Connections.
        await page.click("#sespy_nav_rate")
        await page.wait_for_selector("#rate-connections_table table tbody tr", timeout=30000)
        await page.wait_for_selector("#rate-rater", timeout=30000)  # picker present (register non-empty)

        # 3. Select the first connection row (click a TD — not the TR — per RATE_ROW).
        await page.click(RATE_ROW)
        await page.wait_for_selector("#rate-save_rating", timeout=30000)  # editor rendered

        # 3b. No sign is chosen (#41): Save is refused. A sign picked for one
        #     row and not saved does not carry over to the next row.
        await _wait_sign(page, "")
        await _save_refused(page, 1)
        await _set_select(page, "rate-ed_polarity", "+")
        await _wait_sign(page, "+")
        await _open_row(page, 2)
        await _wait_sign(page, "")
        await _save_refused(page, 2)
        await _open_row(page, 1)
        await _wait_sign(page, "")
        print("rate connections needs a sign: OK")

        # 4. Set a rating and save.
        await _set_select(page, "rate-ed_polarity", "+")
        await page.evaluate(
            "() => { const s=document.getElementById('rate-ed_strength');"
            " if(s){ s.value='strong'; s.dispatchEvent(new Event('change',{bubbles:true})); } }"
        )
        await page.click("#rate-save_rating")

        # 5. Assert the first row's #ratings cell became 1 (poll the re-render).
        ok = False
        for _ in range(20):
            await page.wait_for_timeout(500)
            cells = await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#rate-connections_table table tbody tr:first-child td')).map(td => td.textContent.trim())"
            )
            if cells and "1" in cells:
                ok = True
                break
        assert ok, f"connection row did not reflect the saved rating: {cells}"
        print("rate connections save: OK")

        # --- C3: make the first connection CONTESTED with a 2nd rater ---
        # 1. Add a second stakeholder.
        await page.click("#sespy_nav_stakeholders")
        await page.wait_for_selector("#stakeholders-sh_name", timeout=30000)
        await page.fill("#stakeholders-sh_name", "Coastal NGO")
        await _set_select(page, "stakeholders-sh_type", "government")  # any valid code; reuse C2's proven one
        await page.click("#stakeholders-save_stakeholder")
        await page.wait_for_timeout(1000)

        # 2. Back to Rate Connections; switch the rater to the 2nd stakeholder.
        #    rater_picker is an @render.ui — wait until it has a 2nd option, then
        #    drive by the runtime-generated id via the proven _set_select idiom
        #    (selectedIndex is racy against the async select re-render).
        await page.click("#sespy_nav_rate")
        await page.wait_for_selector("#rate-connections_table table tbody tr", timeout=30000)
        await page.wait_for_function(
            "() => { const s = document.getElementById('rate-rater');"
            " return s && s.options.length >= 2; }",
            timeout=30000,
        )
        ngo_id = await page.evaluate(
            "() => document.getElementById('rate-rater').options[1].value"
        )
        await _set_select(page, "rate-rater", ngo_id)
        await page.wait_for_timeout(500)

        # 3. Switching rater reset sel_idx — RE-CLICK the first row (TD), required.
        await page.click(RATE_ROW)
        await page.wait_for_selector("#rate-save_rating", timeout=30000)

        # Blind mode: rater 2 has NOT rated this connection yet, but rater 1 has.
        # Enabling blind hides the peer value from rater 2 until they submit.
        await page.check("#rate-blind_mode")
        blind_txt = ""
        for _ in range(40):
            await page.wait_for_timeout(500)
            blind_txt = (await page.text_content("#rate-current_ratings")) or ""
            if "blind mode" in blind_txt.lower():
                break
        assert "blind mode" in blind_txt.lower(), f"blind placeholder not shown: {blind_txt!r}"
        assert "/" not in blind_txt, f"peer rating value leaked under blind mode: {blind_txt!r}"

        # 4. The first rater's "+" is not this rater's: the picker is unset.
        #    Rate it with the OPPOSITE sign, then save.
        await _wait_sign(page, "")
        await _set_select(page, "rate-ed_polarity", "-")
        await page.click("#rate-save_rating")

        # 4b. Assert the 2nd-rater save landed (#ratings -> 2) BEFORE polling for
        #     the contested marker, so a silent no-op is self-diagnosing.
        saved2 = False
        for _ in range(20):
            await page.wait_for_timeout(500)
            cells2 = await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#rate-connections_table table tbody tr:first-child td')).map(td => td.textContent.trim())"
            )
            if cells2 and "2" in cells2:
                saved2 = True
                break
        assert saved2, f"2nd-rater save did not land (#ratings != 2): {cells2}"

        # Saving redraws the "Rating as" list: it stays on the 2nd rater.
        await page.wait_for_timeout(1000)
        assert await page.input_value("#rate-rater") == ngo_id, "saving changed the rater"

        # Reveal: rater 2 has now submitted, so blind mode reveals the full peer list.
        # Re-click the row to ensure sel_idx is current (DataGrid may deselect on re-render).
        await page.click(RATE_ROW)
        await page.wait_for_selector("#rate-save_rating", timeout=30000)
        reveal = False
        rtxt = ""
        for _ in range(20):
            await page.wait_for_timeout(500)
            rtxt = (await page.text_content("#rate-current_ratings")) or ""
            if "blind mode" not in rtxt.lower() and "/" in rtxt:
                reveal = True
                break
        assert reveal, f"blind mode did not reveal after submit: {rtxt!r}"
        assert "+/strong" in rtxt and "-/medium" in rtxt, f"signs as chosen: {rtxt!r}"
        await _wait_sign(page, "-")  # an existing rating opens on its own sign

        # 5. Poll until the first row's disagreement cell shows the contested marker.
        contested = False
        for _ in range(20):
            await page.wait_for_timeout(500)
            cells = await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#rate-connections_table table tbody tr:first-child td')).map(td => td.textContent.trim())"
            )
            if any("⚠" in c for c in cells):
                contested = True
                break
        assert contested, f"first connection not marked contested: {cells}"

        # 6. Count caption reads 1.
        count_txt = await page.evaluate(
            "() => { const e=document.getElementById('rate-contested_count');"
            " return e ? e.textContent : ''; }"
        )
        assert "1" in count_txt, f"contested count caption wrong: {count_txt!r}"

        # 7. Filter narrows the table to exactly one row.
        await page.check("#rate-contested_only")
        narrowed = False
        for _ in range(20):
            await page.wait_for_timeout(500)
            n = await page.evaluate(
                "() => document.querySelectorAll('#rate-connections_table table tbody tr').length"
            )
            if n == 1:
                narrowed = True
                break
        assert narrowed, f"contested-only filter did not narrow to 1 row (got {n})"
        print("rate connections contested view: OK")

        # --- Option A: Bayesian toggle adds posterior columns, keeps stored values ---
        await page.uncheck("#rate-contested_only")
        await page.check("#rate-bayesian")
        headers = []
        for _ in range(20):
            await page.wait_for_timeout(500)
            headers = await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#rate-connections_table table thead th')).map(th => th.textContent.trim())"
            )
            if any("P(+)" in h for h in headers):
                break
        assert any("P(+)" in h for h in headers), f"P(+) column missing: {headers}"
        cells_b = await page.evaluate(
            "() => Array.from(document.querySelectorAll("
            "'#rate-connections_table table tbody tr:first-child td')).map(td => td.textContent.trim())"
        )
        assert any("[" in c and "–" in c for c in cells_b), f"no credible interval cell: {cells_b}"
        assert "2" in cells_b and any("⚠" in c for c in cells_b), \
            f"stored #ratings / contested marker changed under the toggle: {cells_b}"
        count_b = await page.evaluate(
            "() => document.getElementById('rate-contested_count').textContent")
        assert "1" in count_b, f"bayesian contested count wrong: {count_b!r}"
        cells_row2 = await page.evaluate(
            "() => Array.from(document.querySelectorAll("
            "'#rate-connections_table table tbody tr:nth-child(2) td')).map(td => td.textContent.trim())"
        )
        assert cells_row2[-2:] == ["—", "—"], \
            f"unrated row should show blank posterior columns: {cells_row2}"
        await page.uncheck("#rate-bayesian")
        for _ in range(20):
            await page.wait_for_timeout(500)
            headers = await page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#rate-connections_table table thead th')).map(th => th.textContent.trim())"
            )
            if headers and not any("P(+)" in h for h in headers):
                break
        assert headers and not any("P(+)" in h for h in headers), \
            f"toggle-off left #rate-connections_table thead empty or P(+) persisted: {headers}"
        print("rate connections bayesian toggle: OK")

        await browser.close()


asyncio.run(main())

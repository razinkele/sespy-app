"""E2E for the Food Web panel.

Each scenario runs on its own fresh page (a new Shiny session), because two of
them guard bugs that only hit the FIRST event of a session:

1. first mark: Select all, then mark ONE link — the results table must appear
   (the first `fw_feed_set` used to be swallowed by `ignore_init`);
2. first Accept: one per-row Accept click must apply (same bug, `fw_accept`);
3. an Accept sets the link's select in place (the table is not re-rendered);
4. two quick (back-to-back) ticks in Members must settle (the group used to
   re-render after each of its own writes and echo values back forever);
5. load the demo model, Accept all (confirming the species list), read the
   trophic levels and download the CSV.
"""
import asyncio
import csv
import io
from pathlib import Path

from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "food_web_demo.json"
SUMMARY_ROWS = "#food_web-fw_summary table tbody tr"
CSV_HEADER = ["id", "label", "trophic_level", "role", "K", "K_bu", "K_td",
              "K_dir", "K_indir", "TI3", "impact", "negative_share"]


async def open_panel(browser, downloads=False):
    page = await (await browser.new_context(accept_downloads=downloads)).new_page()
    await page.set_viewport_size({"width": 1280, "height": 900})
    await page.goto(URL, wait_until="networkidle")
    await page.wait_for_selector("#load_project", state="attached", timeout=60000)
    await page.set_input_files("#load_project", str(FIXTURE))
    await page.wait_for_selector("#sespy_nav_food_web", timeout=60000)
    await page.click("#sespy_nav_food_web")
    await page.wait_for_selector("#food_web-fw_members input[type=checkbox]",
                                 timeout=60000)
    return page


async def checked(page):
    return await page.eval_on_selector_all(
        "#food_web-fw_members input[type=checkbox]",
        "els => els.filter(e => e.checked).map(e => e.value)")


async def first_mark_applies(browser):
    page = await open_panel(browser)
    await page.click("#food_web-fw_select_all")
    await page.wait_for_function(
        "() => document.querySelectorAll('#food_web-fw_links_ui select').length === 8",
        timeout=30000)
    # No results yet: no chart and no CSV button.
    assert await page.locator("#food_web-fw_csv").count() == 0,         "CSV button shown before there are results"
    first = page.locator("#food_web-fw_links_ui select").first
    await first.evaluate("el => { el.__fwKeep = 1; }")
    await first.focus()
    await first.select_option("target_eats_source")
    try:
        await page.wait_for_function(
            f"() => document.querySelectorAll('{SUMMARY_ROWS}').length === 4",
            timeout=10000)
    except Exception:
        raise AssertionError(
            "first feeding mark of the session was dropped: summary is "
            f"{(await page.inner_text('#food_web-fw_summary'))!r}") from None
    print("first mark: results table appears (4 rows)")
    # The link table is not re-rendered by a mark (keeps keyboard focus).
    await page.wait_for_selector("#food_web-fw_csv", timeout=30000)
    kept = await page.locator("#food_web-fw_links_ui select").first.evaluate(
        "el => [el.__fwKeep === 1, document.activeElement === el]")
    assert kept == [True, True], f"link table re-rendered by a mark: [same select, focused] = {kept}"
    print("first mark: link table kept in place, select still focused")
    await page.context.close()


async def first_accept_applies(browser):
    page = await open_panel(browser)
    accept = page.locator(
        "#food_web-fw_suggest_ui li button, #food_web-fw_links_ui li button").first
    await accept.wait_for(timeout=30000)
    await accept.click()
    try:
        await page.wait_for_function(
            "() => document.body.innerText.includes('Added as members')",
            timeout=10000)
    except Exception:
        raise AssertionError(
            "first per-row Accept of the session was dropped; members ticked: "
            f"{await checked(page)}") from None
    assert await checked(page) == ["P", "Z"], await checked(page)
    print("first Accept: applied, P and Z ticked")
    await page.context.close()


async def accept_sets_select_in_place(browser):
    page = await open_panel(browser)
    await page.click("#food_web-fw_select_all")
    sel = page.locator('#food_web-fw_links_ui select[data-link="P|Z|+"]')
    await sel.wait_for(timeout=30000)
    await sel.evaluate("el => { el.__fwKeep = 1; }")
    await page.locator(
        "#food_web-fw_suggest_ui li button[aria-label*='Zooplankton eats']").first.click()
    try:
        await page.wait_for_function(
            "() => document.querySelector("
            "'#food_web-fw_links_ui select[data-link=\"P|Z|+\"]')"
            "?.value === 'target_eats_source'", timeout=10000)
    except Exception:
        raise AssertionError("Accept did not reach the link's select") from None
    assert await sel.evaluate("el => el.__fwKeep === 1"), "link table re-rendered"
    print("Accept: the link's select shows the mark, table kept in place")
    await page.context.close()


async def two_quick_ticks_settle(browser):
    page = await open_panel(browser)
    await page.wait_for_timeout(1500)
    await page.evaluate("""() => {
        window.__renders = 0; window.__sent = 0;
        $(document).on('shiny:value', e => {
            if (e.name === 'food_web-fw_members_ui') window.__renders++; });
        $(document).on('shiny:inputchanged', e => {
            if (e.name === 'food_web-fw_members') window.__sent++; });
    }""")
    boxes = page.locator("#food_web-fw_members input[type=checkbox]")
    # Back to back (each click takes a few tens of ms): the second tick lands
    # while the server is still answering the first.
    await boxes.nth(0).click(no_wait_after=True)
    await boxes.nth(1).click(no_wait_after=True)
    await page.wait_for_timeout(3000)
    a = await page.evaluate("[window.__renders, window.__sent]")
    await page.wait_for_timeout(2000)
    b = await page.evaluate("[window.__renders, window.__sent]")
    print(f"two ticks: [renders, inputs sent] at 3 s {a}, at 5 s {b}")
    assert a == b, f"members group keeps re-rendering / echoing: {a} -> {b}"
    assert await checked(page) == ["P", "Z"], await checked(page)
    print("two ticks: settled with P and Z ticked")
    await page.context.close()


async def accept_all_levels_and_csv(browser):
    page = await open_panel(browser, downloads=True)
    # Suggestions come from the opposite two-way links; accept them all.
    await page.wait_for_selector("#food_web-fw_accept_all", timeout=60000)
    await page.click("#food_web-fw_accept_all")
    # The listed species the click will add (the demo has unmarked species).
    confirm = page.locator("#food_web-fw_accept_all_confirm")
    await confirm.wait_for(timeout=30000)
    await confirm.click()

    rows = page.locator(SUMMARY_ROWS)
    await page.wait_for_function(
        f"() => document.querySelectorAll('{SUMMARY_ROWS}').length === 4",
        timeout=60000)
    assert await rows.count() == 4
    seal = rows.filter(has_text="Seal")
    assert "3.50" in (await seal.first.inner_text()), await seal.first.inner_text()
    print("food web table: 4 rows, Seal level 3.50")
    # No suggestions are left, so "Accept all" is hidden.
    assert await page.locator("#food_web-fw_accept_all").count() == 0,         "Accept all is still shown with no suggestions left"

    await page.wait_for_selector("#food_web-fw_chart img", timeout=30000)
    await page.wait_for_selector("#food_web-fw_csv", timeout=30000)
    async with page.expect_download(timeout=60000) as dl:
        await page.click("#food_web-fw_csv")
    text = Path(await (await dl.value).path()).read_text(encoding="utf-8")
    header = next(csv.reader(io.StringIO(text)))
    assert header == CSV_HEADER, header
    assert len(list(csv.reader(io.StringIO(text)))) == 5
    print("food web csv header:", header)
    await page.context.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        failures = []
        for scenario in (first_mark_applies, first_accept_applies,
                         accept_sets_select_in_place, two_quick_ticks_settle,
                         accept_all_levels_and_csv):
            try:
                await scenario(browser)
            except AssertionError as e:
                print(f"FAIL {scenario.__name__}: {e}")
                failures.append(scenario.__name__)
        await browser.close()
    assert not failures, f"food web e2e failures: {failures}"
    print("\nfood web e2e assertions pass")


asyncio.run(main())

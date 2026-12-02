"""E2E for the Food Web panel: load the demo model, Accept all suggested
feeding links (confirming the species list), read the trophic levels and
download the CSV."""
import asyncio
import csv
import io
from pathlib import Path

from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "food_web_demo.json"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context(accept_downloads=True)).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto(URL, wait_until="networkidle")
        await page.wait_for_selector("#load_project", state="attached", timeout=60000)
        await page.set_input_files("#load_project", str(FIXTURE))
        await page.wait_for_selector("#sespy_nav_food_web", timeout=60000)
        await page.click("#sespy_nav_food_web")

        # Suggestions come from the opposite two-way links; accept them all.
        await page.wait_for_selector("#food_web-fw_accept_all", timeout=60000)
        await page.click("#food_web-fw_accept_all")
        # The listed species the click will add (the demo has unmarked species).
        confirm = page.locator("#food_web-fw_accept_all_confirm")
        await confirm.wait_for(timeout=30000)
        await confirm.click()

        rows = page.locator("#food_web-fw_summary table tbody tr")
        await page.wait_for_function(
            "() => document.querySelectorAll("
            "'#food_web-fw_summary table tbody tr').length === 4", timeout=60000)
        assert await rows.count() == 4
        seal = rows.filter(has_text="Seal")
        assert "3.50" in (await seal.first.inner_text()), await seal.first.inner_text()
        print("food web table: 4 rows, Seal level 3.50")

        async with page.expect_download(timeout=60000) as dl:
            await page.click("#food_web-fw_csv")
        text = Path(await (await dl.value).path()).read_text(encoding="utf-8")
        header = next(csv.reader(io.StringIO(text)))
        assert header[:4] == ["id", "label", "trophic_level", "role"], header
        assert "K" in header and "impact" in header, header
        assert len(list(csv.reader(io.StringIO(text)))) == 5
        print("food web csv header:", header)
        print("\nfood web e2e assertions pass")
        await browser.close()


asyncio.run(main())

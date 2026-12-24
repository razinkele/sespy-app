"""E2E for the ISA Data Entry module: add/remove elements & connections,
verify changes propagate to other modules via event_bus.isa_change."""
import asyncio

from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context()).new_page()
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000", wait_until="networkidle")
        await page.wait_for_timeout(1500)

        # The default tab is CLD — wait for its network container to MOUNT
        # first (mirrors test_cld_e2e) so "tab never rendered under load" is
        # not conflated with "network empty". Then poll the pyvis state. The
        # container-wait + a generous poll window keeps this robust when the
        # machine is loaded and the first render is slow.
        await page.wait_for_selector("#cld-network", timeout=30000)
        for _ in range(30):
            init_count = await page.evaluate("""() => {
              const s = window.pyvisNetworks && window.pyvisNetworks['cld-network'];
              return s && s.nodes ? s.nodes.length : null;
            }""")
            if init_count == 17:
                break
            await page.wait_for_timeout(500)
        before = init_count
        print(f"nodes before: {before}")
        assert before == 17, f"expected 17, got {before}"

        # Open the Edit Data tab
        # The nav is a @render.ui output: it does not exist until the
        # session's first flush (32 s on an idle machine, more under
        # load). Without this the click falls back to Playwright's 30 s
        # default and races startup.
        await page.wait_for_selector("#sespy_nav_entry", timeout=60000)
        await page.click("#sespy_nav_entry")
        await page.wait_for_timeout(2000)

        # Add a new element from the Edit Data panel
        await page.fill("#entry-new_label", "Climate change")
        # Type select — pick "Pressures", NOT the shipped default. The select
        # ships selected="Drivers" (sespy_app/modules/isa_data_entry.py:56-60) and
        # the server falls back to "Drivers" anyway (isa_data_entry.py:195), so
        # choosing "Drivers" here can never fail. input_select renders a plain
        # visible <select> (shiny/ui/_input_select.py:194-195 pins
        # selectize=False), so select_option applies and throws on a wrong id
        # or a missing option — unlike the old `if (el)` no-op.
        await page.select_option("#entry-new_type", "Pressures")
        await page.click("#entry-add_element")
        await page.wait_for_timeout(1500)

        # Switch to CLD and verify the count went up
        await page.click("#sespy_nav_cld")
        await page.wait_for_selector("#cld-network", timeout=30000)
        # 60 s: the CLD output was suspended for the whole Edit Data detour,
        # so the resume + full pyvis rebuild only START at the nav click
        # above, and the registry still holds the stale 17-node DataSet until
        # it lands. The wait_for_selector above only proves the pane is
        # visible again, not that it re-rendered.
        for _ in range(120):
            after_add = await page.evaluate("""() => {
              const s = window.pyvisNetworks && window.pyvisNetworks['cld-network'];
              return s && s.nodes ? s.nodes.length : null;
            }""")
            if after_add == before + 1:
                break
            await page.wait_for_timeout(500)
        print(f"nodes after add: {after_add}")
        assert after_add == before + 1, f"expected {before + 1}, got {after_add}"

        # The chosen type actually has to have reached the server: the new
        # element's id prefix is derived from it (_prefix_for("Pressures")
        # == "P", isa_data_entry.py:38; next_id -> "P004" given seed P001-P003)
        # and the pyvis node id is the element id
        # (sespy_app/modules/cld_visualization.py:221-223).
        new_id = await page.evaluate("""() => {
          const s = window.pyvisNetworks && window.pyvisNetworks['cld-network'];
          const n = s && s.nodes
              ? s.nodes.get().find(x => x.label === 'Climate change') : null;
          return n ? n.id : null;
        }""")
        print(f"new node id: {new_id}")
        assert new_id and new_id.startswith("P"), (
            f"added element should carry type Pressures (id P###), got {new_id}")

        # Verify the metrics module also picked up the change
        await page.click("#sespy_nav_metrics")
        await page.wait_for_selector("#metrics-metrics_network", timeout=30000)
        for _ in range(30):
            metrics_nodes = await page.evaluate("""() => {
              const s = window.pyvisNetworks && window.pyvisNetworks['metrics-metrics_network'];
              return s && s.nodes ? s.nodes.length : null;
            }""")
            if metrics_nodes == before + 1:
                break
            await page.wait_for_timeout(500)
        print(f"metrics nodes after add: {metrics_nodes}")
        assert metrics_nodes == before + 1, f"expected {before + 1}, got {metrics_nodes}"

        await page.click("#sespy_nav_entry")
        await page.wait_for_timeout(1500)

        # --- delay select on the connection form (delay-aware Loop Analysis) ---
        delay_opts = await page.evaluate(
            "() => { const el=document.getElementById('entry-new_delay');"
            " return el ? Array.from(el.options).map(o => o.value) : null; }"
        )
        print("delay options:", delay_opts)
        assert delay_opts == ["immediate", "short", "long"], f"unexpected: {delay_opts}"

        # --- the sign is the user's to choose (razinkele/SESPy#41) -----------
        sign = "#entry-new_polarity"
        status = ("n => (document.getElementById('entry-status_line')?.textContent || '')"
                  ".includes(n + ' connections')")
        refused = (".shiny-notification:has-text("
                   "'Choose a sign for the connection before adding it.')")
        assert await page.input_value(sign) == "", "a sign is chosen at the start"
        await page.wait_for_function(status, arg=20, timeout=30000)

        await page.select_option("#entry-new_source", "D001")
        await page.select_option("#entry-new_target", "GB01")
        await page.click("#entry-add_connection")
        await page.wait_for_selector(refused, timeout=15000)
        await page.wait_for_function(status, arg=20, timeout=5000)
        print("Add refused without a sign")
        await page.screenshot(path="tests/screenshots/data_entry.png")

        await page.select_option(sign, "-")
        await page.click("#entry-add_connection")
        await page.wait_for_function(status, arg=21, timeout=30000)
        # The new row is the last one and the grid draws only the rows in view,
        # so scroll down on every poll. Its polarity must be the sign picked.
        await page.wait_for_function(
            "() => { document.querySelectorAll('#entry-connections_table *').forEach("
            "e => { if (e.scrollHeight > e.clientHeight) e.scrollTop = e.scrollHeight; });"
            " return Array.from(document.querySelectorAll('#entry-connections_table tbody tr'))"
            ".some(r => { const c = Array.from(r.cells).map(x => x.textContent.trim());"
            " return c.some(x => x.startsWith('D001')) && c.some(x => x.startsWith('GB01'))"
            " && c.includes('-'); }); }", timeout=15000)
        await page.wait_for_function(
            "() => document.getElementById('entry-new_polarity').value === ''", timeout=15000)
        print("D001 -> GB01 added with '-', picker back to unset")

        # The server must see the reset too, not only the page: a second Add
        # without a new choice is refused.
        await page.wait_for_selector(refused, state="detached", timeout=15000)
        await page.wait_for_function(
            "() => document.getElementById('entry-new_source')?.value === ''", timeout=15000)
        await page.select_option("#entry-new_source", "D002")
        await page.select_option("#entry-new_target", "GB01")
        await page.click("#entry-add_connection")
        await page.wait_for_selector(refused, timeout=15000)
        await page.wait_for_function(status, arg=21, timeout=5000)
        print("second Add refused: the reset reached the server")

        print("\ndata-entry e2e assertions pass — add propagates 5-way")
        await browser.close()


asyncio.run(main())

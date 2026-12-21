"""AT-007: a burst of selections must not paint an obsolete source response."""
import asyncio
import shutil
import tempfile
from pathlib import Path
from threading import Thread
import sys
from playwright.async_api import async_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


async def exercise(server):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = await browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.add_init_script("""(() => {
              const original=window.fetch.bind(window)
              window.__sourceOrder=[];window.__sourceSequence=0
              const releaseFirst=new Promise(resolve=>{window.__releaseFirstSource=resolve})
              window.fetch=async (input,options={})=>{
                if(!window.__raceEnabled||!String(input).includes('/api/lines/'))return original(input,options)
                const sequence=++window.__sourceSequence
                // Simulate a transport that cannot abort an already received response.
                const response=await original(input,{...options,signal:undefined})
                if(sequence===1)await releaseFirst
                window.__sourceOrder.push(sequence)
                return response
              }
            })()""")
            await page.goto(f"http://127.0.0.1:{server.server_port}/")
            await expect(page.locator("#jump option").first).to_be_attached(timeout=20000)
            await page.evaluate("window.__raceEnabled=true")
            final_id = await page.evaluate("""async () => {
              const select = document.getElementById('jump');
              const ids = [...select.options].map(o => o.value);
              for (let i = 0; i < 100; i++) {
                select.value = ids[i % ids.length];
                select.dispatchEvent(new Event('change'));
                await new Promise(requestAnimationFrame);
              }
              return select.value;
            }""")
            await expect(page.locator("#status")).to_contain_text(final_id)
            await expect(page.locator("#spec .raw.selected").first).to_be_attached()
            await page.wait_for_function("window.__sourceOrder.some(n=>n>1)", timeout=20000)
            selected_before = await page.locator("#spec .raw.selected").evaluate_all(
                "rows => rows.map(row => [row.dataset.sourceLine, row.textContent])")
            await page.evaluate("window.__releaseFirstSource()")
            await page.wait_for_function("window.__sourceOrder.includes(1)", timeout=20000)
            await page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
            await expect(page.locator("#status")).to_contain_text(final_id)
            await expect(page.locator("#spec .raw.selected").first).to_be_attached()
            model = server.state.versions[0]
            requirement = model.records[final_id]
            expected_lines = set()
            for anchor_id in requirement["sourceAnchors"]:
                span = model.anchor_spans[anchor_id]
                expected_lines.update(range(span["startLine"], span["endLine"] + 1))
            painted_lines = await page.locator("#spec .raw.selected").evaluate_all(
                "(rows) => rows.map(row => Number(row.dataset.sourceLine))")
            selected_after = await page.locator("#spec .raw.selected").evaluate_all(
                "rows => rows.map(row => [row.dataset.sourceLine, row.textContent])")
            assert selected_after == selected_before, (selected_before, selected_after)
            assert painted_lines and set(painted_lines) <= expected_lines, (final_id, painted_lines, expected_lines)
            order = await page.evaluate("window.__sourceOrder")
            assert any(n > 1 for n in order[:order.index(1)]), f"reverse response order not exercised: {order}"
            assert not errors, errors
        finally:
            await browser.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        project = shutil.copytree(serve.PROJECT, Path(folder) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with (project / "rtl/sync_fifo.sv").open("ab") as rtl:
            rtl.write(b"\n" + b"// additional context\n" * 300)
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                asyncio.run(exercise(server))
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()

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
            delayed_requests = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            async def delayed(route):
                delayed_requests.append(route.request.url)
                await asyncio.sleep(0.18)
                try:
                    await route.continue_()
                except Exception:
                    # A newer selection can cancel the request.
                    pass

            await page.route("**/api/lines/**", delayed)
            await page.goto(f"http://127.0.0.1:{server.server_port}/")
            await expect(page.locator("#jump option").first).to_be_attached(timeout=20000)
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
            await expect(page.locator("#spec .raw").first).to_be_attached()
            await page.wait_for_timeout(500)
            await expect(page.locator("#status")).to_contain_text(final_id)
            await expect(page.locator("#spec .raw.selected").first).to_be_attached()
            assert delayed_requests, "source response delay was not exercised"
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

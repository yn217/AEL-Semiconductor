"""AT-007: a burst of selections must not paint an obsolete source response, and the viewer must settle."""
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
              window.__sourceOrder=[];window.__sourceSequence=0;window.__held=[]
              window.fetch=async (input,options={})=>{
                if(!window.__raceEnabled||!String(input).includes('/api/lines/'))return original(input,options)
                const sequence=++window.__sourceSequence
                // Simulate a transport that cannot abort an already received response.
                const response=await original(input,{...options,signal:undefined})
                await new Promise(release=>window.__held.push({sequence,release}))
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
            held_sequences = await page.evaluate("""async () => {
              let last = -1, stable = 0;
              while (stable < 10) {
                await new Promise(r => setTimeout(r, 100));
                const n = window.__held.length;
                stable = n === last ? stable + 1 : 0;
                last = n;
              }
              return window.__held.map(item => item.sequence);
            }""")
            latest_sequence = await page.evaluate("window.__sourceSequence")
            assert len(held_sequences) > 1, f"burst did not hold several responses: {held_sequences}"
            assert max(held_sequences) == latest_sequence, (held_sequences, latest_sequence)
            selected_before = await page.locator("#spec .raw.selected").evaluate_all(
                "rows => rows.map(row => [row.dataset.sourceLine, row.textContent])")
            await page.evaluate("""async () => {
              const items = window.__held.splice(0).reverse();
              // Deliver obsolete responses on separate frames so each can attempt
              // to paint before the next response arrives.
              for (const item of items) {
                item.release();
                await new Promise(requestAnimationFrame);
              }
            }""")
            await page.wait_for_function("n => window.__sourceOrder.length === n", arg=len(held_sequences), timeout=20000)
            order = await page.evaluate("window.__sourceOrder")
            assert order == list(reversed(held_sequences)), (held_sequences, order)
            await expect(page.locator("#status")).to_contain_text(final_id)
            await expect(page.locator("#spec .raw.selected").first).to_be_attached()
            await page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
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
            await page.evaluate("""() => {
              window.__mutations = 0;
              window.__mutationLog = [];
              new MutationObserver(list => {
                window.__mutations += list.length;
                for (const m of list) window.__mutationLog.push(`${m.type} ${m.target.nodeName}#${m.target.id}.${m.target.className}`);
              }).observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
            }""")
            previous, settled = None, False
            for _ in range(20):
                await page.wait_for_timeout(500)
                current = await page.evaluate("[window.__sourceSequence, window.__mutations, window.__held.length]")
                if current == previous:
                    settled = True
                    break
                previous = current
            log = await page.evaluate("window.__mutationLog.slice(-12)")
            assert settled, ("viewer did not settle after the burst", current, log)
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

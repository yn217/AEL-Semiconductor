"""AT-007: real related-page responses released out of order in an isolated project."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from generate_scale_project import generate


def main():
    with TemporaryDirectory() as tmp:
        project = generate(Path(tmp) / "project", requirements=110, rtl_lines=552, short_lines=2)
        traces = project / ".sael/traces"
        originals = [json.loads(p.read_text(encoding="utf8")) for p in sorted(traces.glob("*.json"))]
        for owner in range(2):
            # The window is compacted only above 1024 implementation links.
            # Keep distinct RTL anchors so the resulting impact has real pages.
            for i, trace in enumerate(originals[10 + owner * 10:530 + owner * 10]):
                key = f"TR-RACE-{owner}-{i:03d}"
                record = dict(trace, id=key, title=key, **{"from": {"id": f"REQ-SCALE-{owner:06d}"}})
                (traces / (key + ".json")).write_text(json.dumps(record), encoding="utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script(r"""(() => {
                  const fetchReal = window.fetch.bind(window);
                  window.relatedRace = [];
                  window.requestPaths = [];
                  window.windowsReady = new Set();
                  window.fetch = (input, options) => {
                    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
                    window.requestPaths.push(url.pathname + url.search);
                    if (url.pathname.includes('/window/')) {
                      return fetchReal(input, options).then(response => {
                        const id = url.pathname.split('/').at(-1);
                        const read = response.json.bind(response);
                        response.json = async () => {
                          const data = await read();
                          if (data.impact) requestAnimationFrame(() => requestAnimationFrame(() => window.windowsReady.add(id)));
                          return data;
                        };
                        return response;
                      });
                    }
                    if (!/\/impact\/REQ-SCALE-00000[01]$/.test(url.pathname) || url.searchParams.get('start') !== '100')
                      return fetchReal(input, options);
                    const entry = {signal: options?.signal, ready: false};
                    window.relatedRace.push(entry);
                    // Simulate a transport that delivers even after cancellation.
                    return new Promise((resolve, reject) => {
                      fetchReal(input, {...options, signal: undefined}).then(async response => {
                        const body = await response.arrayBuffer();
                        entry.release = fail => resolve(fail ? new Response('', {status: 503}) :
                          new Response(body, {status: response.status, headers: response.headers}));
                        entry.ready = true;
                      }, reject);
                    });
                  };
                })()""")
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                try:
                    page.locator('#jump option[value="REQ-SCALE-000001"]').wait_for(state="attached")
                except Exception:
                    raise AssertionError((errors, page.locator('body').inner_text()[:1000], server.state.summary))
                for step in range(100):
                    owner = f"REQ-SCALE-{(step // 2) % 2:06d}"
                    page.locator("#jump").select_option(owner)
                    page.wait_for_function("id => document.querySelector('#links').dataset.owner===id", arg=owner)
                    try:
                        page.wait_for_function("id => window.windowsReady.has(id)", arg=owner, timeout=10000)
                    except Exception:
                        raise AssertionError((step, owner, page.evaluate("[...window.windowsReady]"),
                                              page.evaluate("window.requestPaths.filter(x=>x.includes('/window/')).slice(-8)"), errors))
                    if step % 2 == 0:
                        continue
                    page.locator('[data-link-page="1"]').click()
                    try:
                        page.wait_for_function("n => window.relatedRace.length===n", arg=(step + 1) // 2, timeout=5000)
                    except Exception:
                        raise AssertionError((step, page.evaluate("window.relatedRace.length"), page.evaluate("window.requestPaths.slice(-12)"),
                                              page.locator('#links').get_attribute('data-owner')))
                page.wait_for_function("window.relatedRace.every(x=>x.ready)")
                page.evaluate("window.relatedRace.at(-1).release(false)")
                page.locator('[data-link-page="-1"]').wait_for()
                expected = page.locator("#links").inner_html()
                for index in reversed(range(49)):
                    page.evaluate("""async i => {
                      window.relatedRace[i].release(i % 2 === 0);
                      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                    }""", index)
                    assert page.locator("#links").inner_html() == expected
                    assert not page.locator("#notice").inner_text()
                assert page.locator("#jump").input_value() == "REQ-SCALE-000001"
                assert not errors, errors
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    print("Related page reverse responses: PASS")


if __name__ == "__main__":
    main()

"""Measure the production RTL pane with the same generated assignments as render.mjs."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import serve


def measure(playwright, lines, samples, channel, measure_heap=False):
    with TemporaryDirectory(prefix="sael-viewer-spike-") as folder:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fixture",
                                   ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        path = project / "rtl/sync_fifo.sv"
        original = path.read_text("utf8")
        prefix = original.count("\n") + 2
        generated = "\n".join(f"assign sig_{i} = req & !full;" for i in range(lines))
        path.write_text(original + "\nmodule scale(input logic req, full);\n" + generated +
                        "\nendmodule\n", encoding="utf8")
        # The fixture's original anchors are stale by design. The source pane
        # remains available for inspection while the project is indexed.
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project, server.sources = project, {}
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
            results = []
            try:
                context = browser.new_context(viewport={"width": 1920, "height": 1080})
                for sample in range(samples):
                    page = context.new_page()
                    try:
                        page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="domcontentloaded")
                        field = page.locator("#rtl .paging input")
                        try:
                            field.wait_for(timeout=30000)
                        except Exception:
                            print(json.dumps(page.evaluate("""()=>({
                              notice:document.querySelector('#notice')?.textContent,
                              rtl:document.querySelector('#rtl')?.textContent.slice(0,200),
                              status:document.querySelector('#status')?.textContent,
                              hidden:document.querySelector('#rtl')?.hidden,
                              right:document.querySelector('#right-kind')?.value})"""), ensure_ascii=True))
                            raise
                        cdp = context.new_cdp_session(page) if measure_heap else None
                        def heap():
                            cdp.send("HeapProfiler.collectGarbage")
                            return cdp.send("Runtime.getHeapUsage")
                        before = heap() if cdp else None
                        # Time an explicit open of the first generated line.
                        def jump(line, signal):
                            field.fill(str(line))
                            return field.evaluate("""(input,{line,signal})=>{
                              const start=performance.now()
                              input.value=String(line)
                              input.form.requestSubmit()
                              return new Promise((resolve,reject)=>{
                                let stable=0
                                function frame(){
                                  const pane=document.querySelector('#rtl')
                                  const row=pane.querySelector('[data-source-line="'+line+'"]')
                                  const p=pane.getBoundingClientRect(), r=row?.getBoundingClientRect()
                                  stable=r&&row.textContent.includes(signal)&&r.bottom>p.top&&r.top<p.bottom?stable+1:0
                                  if(stable>=3){resolve(performance.now()-start);return}
                                  if(performance.now()-start>30000){reject(Error('Line reveal timeout'));return}
                                  requestAnimationFrame(frame)
                                }
                                requestAnimationFrame(frame)
                              })
                            }""", {"line": line, "signal": signal})
                        initial = jump(prefix + 1, "sig_0 ")
                        reveal = jump(prefix + lines, f"sig_{lines - 1} ")
                        rows = page.locator("#rtl .row").count()
                        if rows > 192:
                            raise RuntimeError(f"Unexpected mounted row count: {rows}")
                        result = dict(lines=lines, sample=sample, openWindowMs=initial,
                                      revealMs=reveal, mountedRows=rows)
                        if cdp:
                            after = heap()
                            result["heap"] = dict(before=before, after=after,
                                                  usedDelta=after["usedSize"] - before["usedSize"])
                            cdp.detach()
                        results.append(result)
                    finally:
                        page.close()
                context.close()
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--lines", type=int, nargs="+", default=[10000, 100000])
    parser.add_argument("--report", type=Path)
    parser.add_argument("--heap", action="store_true", help="Measure retained Chromium JavaScript heap")
    args = parser.parse_args()
    if args.samples < 1 or min(args.lines) < 1:
        parser.error("samples and lines must be positive")
    with sync_playwright() as playwright:
        results = [row for lines in args.lines
                   for row in measure(playwright, lines, args.samples, args.channel, args.heap)]
    report = dict(os=platform.platform(), channel=args.channel, results=results,
                  scope="Production source window jumps after startup; index and initial page load excluded.")
    output = json.dumps(report, indent=2)
    print(output)
    if args.report:
        args.report.write_text(output + "\n", encoding="utf8")


if __name__ == "__main__":
    main()

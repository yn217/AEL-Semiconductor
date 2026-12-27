"""Restore a logical source location after navigating away from a virtual window."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def position(page):
    return page.locator("#rtl").evaluate("""pane => {
      const top=pane.getBoundingClientRect().top
      const header=pane.querySelector('.paging')?.getBoundingClientRect().height||0
      const row=[...pane.querySelectorAll('.row,.raw')].find(r=>r.getBoundingClientRect().bottom>top+header)
      return row?{line:Number(row.dataset.sourceLine),offset:row.getBoundingClientRect().top-top,x:pane.scrollLeft}:null
    }""")


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with (project / "rtl/sync_fifo.sv").open("a", encoding="utf8") as source:
            source.write("\n" + "\n".join(f"// history line {i}" for i in range(2500)))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 700})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
                        page.locator("#jump").select_option("REQ-FIFO-002")
                        paging = page.locator("#rtl .paging").first
                        field = paging.locator("input[type=number]")
                        field.wait_for()
                        field.fill("1800")
                        paging.get_by_role("button", name="移動").click()
                        page.wait_for_function("""() => [...document.querySelectorAll('#rtl [data-source-line]')]
                          .some(r=>r.dataset.sourceLine==='1800')""")
                        before = position(page)
                        assert before and before["line"] > 1000, before
                        page.locator("#jump").select_option("REQ-FIFO-003-A")
                        expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
                        page.locator("#back").click()
                        expect(page.locator("#jump")).to_have_value("REQ-FIFO-002")
                        page.wait_for_function("""p => {
                          const pane=document.querySelector('#rtl')
                          const row=pane.querySelector('[data-source-line="'+p.line+'"]')
                          return row && Math.abs(row.getBoundingClientRect().top-pane.getBoundingClientRect().top-p.offset)<3
                        }""", arg=before, timeout=30000)
                        after = position(page)
                        assert abs(after["line"] - before["line"]) <= 1, (before, after)
                        page.reload()
                        page.wait_for_function("""p => {
                          const pane=document.querySelector('#rtl')
                          const row=pane.querySelector('[data-source-line="'+p.line+'"]')
                          return row && Math.abs(row.getBoundingClientRect().top-pane.getBoundingClientRect().top-p.offset)<3
                        }""", arg=before, timeout=30000)
                        page.locator("#artifact-tabs").get_by_role("button", name="＋ ファイル").click()
                        picker = page.get_by_role("dialog", name="比較ファイルを開く")
                        picker.locator("input").fill("rtl/sync_fifo.sv")
                        picker.get_by_role("button", name="rtl/sync_fifo.sv · rtl").click()
                        paging = page.locator("#rtl .paging").first
                        field = paging.locator("input[type=number]")
                        field.wait_for()
                        field.fill("2100")
                        paging.get_by_role("button", name="移動").click()
                        page.wait_for_function("""() => !!document.querySelector('#rtl [data-source-line="2100"]')""")
                        pinned = position(page)
                        page.locator("#jump").select_option("REQ-FIFO-003-A")
                        page.locator("#back").click()
                        expect(page.locator("#jump")).to_have_value("REQ-FIFO-002")
                        page.wait_for_function("""p => {
                          const pane=document.querySelector('#rtl')
                          const row=pane.querySelector('[data-source-line="'+p.line+'"]')
                          return row && Math.abs(row.getBoundingClientRect().top-pane.getBoundingClientRect().top-p.offset)<3
                        }""", arg=pinned, timeout=30000)
                        page.reload()
                        page.wait_for_function("""p => {
                          const pane=document.querySelector('#rtl')
                          const row=pane.querySelector('[data-source-line="'+p.line+'"]')
                          return row && Math.abs(row.getBoundingClientRect().top-pane.getBoundingClientRect().top-p.offset)<3
                        }""", arg=pinned, timeout=30000)
                        assert not errors, errors
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()

"""Focused viewport acceptance for the side-by-side semiconductor workbench."""
import sys
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with sync_playwright() as playwright, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.locator("#spec .raw").first.wait_for()
        page.locator("#rtl .row").first.wait_for()
        # Whitespace between syntax tokens must occupy space in the rendered line.
        spaced = page.evaluate("""() => {
          const rows = [...document.querySelectorAll('#rtl .row')]
          for (const row of rows) for (const node of row.childNodes) {
            if (node.nodeType !== Node.TEXT_NODE || !/^ +$/.test(node.textContent)) continue
            const range = document.createRange()
            range.selectNodeContents(node)
            if (range.getBoundingClientRect().width > 0) return true
          }
          return false
        }""")
        assert spaced, "syntax token whitespace is collapsed"

        # A high-fanout requirement must not push the source pane out of view.
        fanout = page.evaluate("""() => {
          const bar=document.querySelector('#links'), fragment=document.createDocumentFragment(), nodes=[]
          for(let i=0;i<100;i++){
            const button=document.createElement('button')
            button.textContent='関連範囲 '+i+' · rtl/subsystem/module.sv L1234'
            nodes.push(button);fragment.append(button)
          }
          bar.append(fragment)
          const result={height:bar.clientHeight,scrollWidth:bar.scrollWidth,width:bar.clientWidth,
            rtlHeight:document.querySelector('#rtl').clientHeight}
          nodes.forEach(node=>node.remove())
          return result
        }""")
        assert fanout["height"] < 80 and fanout["scrollWidth"] > fanout["width"], fanout
        assert fanout["rtlHeight"] >= 100, fanout

        # Large catalogs add a search input beside the requirement selector.
        search_layout = page.evaluate("""() => {
          const input=document.createElement('input');input.type='search'
          document.querySelector('#jump').before(input)
          const result={height:input.getBoundingClientRect().height,
            rtlHeight:document.querySelector('#rtl').clientHeight}
          input.remove();return result
        }""")
        assert search_layout["height"] < 50 and search_layout["rtlHeight"] >= 100, search_layout

        # 1536x864 and 1280x720 also model the CSS viewport after 125%/150%
        # desktop zoom on a 1920x1080 display.
        for width, height in ((1280, 720), (1536, 864), (1920, 1080), (2560, 1440)):
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(40)
            metrics = page.evaluate("""() => ({
              viewport: innerWidth,
              document: document.documentElement.scrollWidth,
              left: document.querySelector('#spec').getBoundingClientRect().width,
              right: document.querySelector('#rtl').parentElement.getBoundingClientRect().width,
              height: innerHeight,
          rtlHeight: document.querySelector('#rtl').clientHeight,
              bottom: document.querySelector('footer').getBoundingClientRect().bottom
            })""")
            assert metrics["document"] <= metrics["viewport"], (width, metrics)
            assert metrics["rtlHeight"] >= 100, (width, metrics)
            assert metrics["left"] >= 360 and metrics["right"] >= 360, (width, metrics)
            assert metrics["bottom"] <= metrics["height"], (width, metrics)
            controls = page.evaluate("""() => [...document.querySelectorAll('#workspace h2')].flatMap(header => {
              const box = header.getBoundingClientRect()
              return [...header.querySelectorAll('button,select')].filter(el => el.getClientRects().length && !el.closest('details:not([open])')).map(el => {
                const r = el.getBoundingClientRect()
                return {text: el.textContent, fits: r.left >= box.left && r.right <= box.right + 1 &&
                  r.top >= box.top && r.bottom <= box.bottom + 1 && r.height <= 40}
              })
            })""")
            assert all(control["fits"] for control in controls), (width, controls)

        spec_scroll = page.locator("#spec").evaluate("element => { element.scrollTop = 80; return element.scrollTop }")
        assert spec_scroll > 0, spec_scroll
        page.locator("#right-kind").select_option("pattern")
        assert page.locator("#verification .pattern-card").count() > 0
        page.wait_for_function("value => document.getElementById('spec').scrollTop === value", arg=spec_scroll)
        page.locator("#verification .pattern-card").first.click()
        page.locator("#right-kind").select_option("sva")
        assert "承認済みの観測コードはありません" in page.locator("#verification").inner_text()
        page.locator("#right-kind").select_option("rtl")
        assert not errors, errors
        print("1280/1536/1920/2560 CSS px: panes >=360px, no horizontal overflow")
        print("Spec scroll retained across Pattern/SVA/RTL switching")
        browser.close()
        server.shutdown()
        thread.join(timeout=2)


if __name__ == "__main__":
    main()

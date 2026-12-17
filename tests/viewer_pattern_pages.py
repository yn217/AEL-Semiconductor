from viewer_helpers import enable_follow
"""Exercise high-fanout verification pattern paging in the browser."""
from pathlib import Path
import sys
from threading import Thread
from types import SimpleNamespace
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from browse import BrowseIndex, PATTERN_PAGE, PATTERN_WINDOW_LIMIT


def main():
    rows, sources = serve.snapshot()
    pattern = next(row for row in rows if row["kind"] == "VerificationPattern")
    observed = next(row for row in rows if row["kind"] == "Trace" and row["relation"] == "observed_by")
    other_anchor = next(row for row in rows if row["kind"] == "Anchor" and row["valid"]
                        and row["artifact"] == observed["to"]["id"]
                        and row["id"] != observed["anchors"][0]["anchorId"]
                        and row["snapshot"]["span"]["startLine"] !=
                        next(a for a in rows if a["id"] == observed["anchors"][0]["anchorId"])["snapshot"]["span"]["startLine"])
    count = PATTERN_WINDOW_LIMIT + 35
    for i in range(count):
        pid = f"VP-SYN-{i:04}"
        rows.append(dict(pattern, id=pid, title=f"Synthetic {i}", requirements=["REQ-FIFO-003-A"]))
        trace = dict(observed, id=f"TR-SYN-{i:04}", **{"from": dict(observed["from"], id=pid)})
        if i == count - 1:
            trace["anchors"] = [dict(observed["anchors"][0], anchorId=other_anchor["id"])]
        rows.append(trace)
    index = BrowseIndex(rows)
    window = index.window("REQ-FIFO-003-A")
    assert len(window["patternPage"]["ids"]) == PATTERN_PAGE
    assert window["patternPage"]["total"] >= count
    assert not any(r["id"] == "VP-SYN-0030" for r in window["records"])

    class Fixture(serve.Handler):
        def log_message(self, *_args):
            pass

        def respond(self):
            if self.path != "/api/snapshot":
                return super().respond()
            self.send(serve.encode(dict(records=index.catalog, page=192, windowed=True,
                lazyAnchors=index.lazy_anchors, snapshotId="a" * 64, session=self.server.state.token)))

    with serve.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.versions = (SimpleNamespace(snapshot_id="a" * 64, browse=index, sources=sources),)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    enable_follow(page)
                    page.locator("#right-kind").select_option("sva")
                    expect(page.locator("#summary [data-id=assert]")).to_contain_text("SVA")
                    target_line = other_anchor["snapshot"]["span"]["startLine"]
                    expect(page.locator("#verification .row").first).to_be_attached()
                    if page.locator("#verification input").count():
                        page.locator("#verification input").fill(str(target_line))
                        page.locator("#verification input").press("Enter")
                    expect(page.locator(f'#verification .row[data-line="{target_line}"] mark').first).to_be_attached()
                    page.locator("#right-kind").select_option("pattern")
                    expect(page.locator("#verification .pattern-card").first).to_be_visible()
                    page.locator('#verification [data-pattern-page="1"]').first.click()
                    expect(page.locator("#verification .pattern-card").first).to_contain_text("Synthetic")
                    page.locator("#verification .pattern-card").first.locator("[data-checkpoint]").first.click()
                    page.locator("#right-kind").select_option("sva")
                    expect(page.locator("#verification .row").first).to_be_attached()
                    page.locator("#pattern-back").click()
                    expect(page.locator("#verification .pattern-card").first).to_be_visible()
                    page.reload()
                    expect(page.locator("#verification .pattern-card.active")).to_be_visible()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

from viewer_helpers import enable_follow, show_candidate
"""Focused headless check for a large composite requirement."""
from pathlib import Path
import sys
from threading import Thread
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from browse import BrowseIndex, SUBTREE_WINDOW_LIMIT
from source_index import Source, version

if __name__ == "__main__":
    rows, sources = serve.snapshot()
    temporary = TemporaryDirectory()
    rtl = Path(temporary.name) / "large.sv"
    lines = ["logic signal_name;"] * 500
    if "--long-line" in sys.argv:
        lines[349] = "信号🙂" * 400_000
    rtl.write_text("\n".join(lines), encoding="utf-8")
    source = Source(rtl, version(rtl.stat()))
    sources["ART-RTL"] = source
    artifact = next(row for row in rows if row.get("id") == "ART-RTL")
    artifact.update(lines=source.lines, hash=source.hash)
    artifact.pop("text", None)
    root = "REQ-FIFO-003-A"
    anchor = next(row for row in rows if row.get("id") == "ANC-RTL-WR-ACCEPT")
    for i in range(SUBTREE_WINDOW_LIMIT + 10):
        key = f"REQ-CHILD-{i:04}"
        aid = f"ANC-CHILD-{i:04}"
        rows.append(dict(anchor, id=aid))
        rows.append(dict(id=key, kind="Requirement", title=key, parent=root, sourceAnchors=[]))
        rows.append(dict(id=f"TR-CHILD-{i}", kind="Trace", **{"from": {"id": key},
            "to": {"id": "ART-RTL"}}, relation="implemented_by", reviewState="proposed",
            anchors=[dict(anchorId=aid, role="implementation")]))
    rows.append(dict(id="ANC-FAR", kind="Anchor", valid=True, artifact="ART-RTL",
                     snapshot=dict(span=dict(startLine=350, endLine=350, startColumn=1, endColumn=6))))
    rows.append(dict(id="TR-FAR", kind="Trace", **{"from": {"id": root}, "to": {"id": "ART-RTL"}},
                     relation="implemented_by", reviewState="proposed",
                     anchors=[dict(anchorId="ANC-FAR", role="implementation")]))
    if "--long-line" in sys.argv:
        rows.append(dict(id="ANC-FAR-COLUMN", kind="Anchor", valid=True, artifact="ART-RTL",
                         snapshot=dict(span=dict(startLine=350, endLine=350,
                                                 startColumn=1_000_001, endColumn=1_000_004))))
        rows.append(dict(id="TR-FAR-COLUMN", kind="Trace", **{"from": {"id": root}, "to": {"id": "ART-RTL"}},
                         relation="implemented_by", reviewState="proposed",
                         anchors=[dict(anchorId="ANC-FAR-COLUMN", role="implementation")]))
    if "--lazy" in sys.argv:
        for i in range(20_001):
            rows.append(dict(id=f"ANC-DENSE-{i:05}", kind="Anchor", valid=True, artifact="ART-RTL",
                             snapshot=dict(span=dict(startLine=26, endLine=26, startColumn=1, endColumn=5))))
    index = BrowseIndex(rows)
    revision = "3" * 64
    payload = serve.encode(dict(records=index.catalog, page=192, windowed=True,
                                lazyAnchors=index.lazy_anchors, snapshotId=revision, session="fixture-session"))


    class Fixture(serve.Handler):
        def respond(self):
            if self.path != "/api/snapshot":
                return super().respond()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload)


    with serve.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.token = "fixture-session"
        server.state.poll = lambda: None
        server.state.versions = (SimpleNamespace(snapshot_id=revision, browse=index, sources=sources),)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#links")).to_contain_text("子要求経由")
                expect(page.locator("#links")).to_contain_text(str(SUBTREE_WINDOW_LIMIT + 10))
                page.locator('#links [data-link-page="1"]').first.click()
                expect(page.locator("#links")).to_contain_text("101–200")
                page.locator('#links [data-link-page="-1"]').first.click()
                expect(page.locator("#links")).to_contain_text("1–100")
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#rtl .selected").first).to_be_visible()
                page.locator("#rtl input").fill("350")
                page.locator("#rtl input").press("Enter")
                expect(page.locator('#rtl .selected[data-line="350"]')).to_be_visible()
                if "--long-line" in sys.argv:
                    page.locator('#links [data-id="ANC-FAR-COLUMN"]').click()
                    expect(page.locator('#rtl [data-column-line="350"]')).to_have_attribute("data-column-start", "1000001")
                    page.locator('#rtl [data-column-line="350"]').click()
                    dialog = page.locator('dialog[aria-label="原文の列表示"]')
                    expect(dialog.locator("pre mark")).to_have_text("号🙂信")
                    dialog.locator("input").fill("1")
                    dialog.locator("form button").click()
                    expect(dialog.locator('[role="status"]')).to_contain_text("列 1")
                    dialog.locator("input").fill("1000001")
                    dialog.locator("form button").click()
                    expect(dialog.locator('[role="status"]')).to_contain_text("1000001")
                    expect(dialog.locator("pre mark")).to_have_text("号🙂信")
                    dialog.locator("[data-next]").click()
                    expect(dialog.locator('[role="status"]')).to_contain_text("1004097")
                    expect(dialog.locator("pre mark")).to_have_count(0)
                    dialog.locator("[data-close]").click()
                if index.lazy_anchors:
                    page.locator("#rtl input").fill("26")
                    page.locator("#rtl input").press("Enter")
                    page.locator('#rtl [data-hit][data-line="26"]').click()
                    expect(page.locator("#status")).to_contain_text("アンカー 1–64")
                    page.locator('#status [data-hit-anchor-step="1"]').click()
                    expect(page.locator("#status")).to_contain_text("アンカー 65–128")
                    linked = browser.new_page()
                    linked.on("pageerror", lambda error: print("Page error:", error))
                    linked.goto(f"http://127.0.0.1:{server.server_port}/#req={root}&rev={revision}&follow&anchor=ANC-FAR")
                    expect(linked.locator('#rtl .selected[data-line="350"]')).to_be_visible()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
            temporary.cleanup()

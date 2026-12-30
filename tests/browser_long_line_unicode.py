"""AT-021: a linked RTL range beyond a long UTF-8/CRLF source line."""
from hashlib import sha256
from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory
from threading import Thread
import json
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        copytree(serve.PROJECT, project, ignore=ignore_patterns(".sael-cache", ".sael-workbench"))
        rtl = project / "rtl/sync_fifo.sv"
        statement = "rd_data <= mem[rd_ptr];"
        original = rtl.read_bytes().decode("utf8").replace("\r\n", "\n")
        assert original.count(statement) == 1
        prefix = "        /*" + "信号🙂" * 6000 + "*/ "
        content = original.replace("        " + statement, prefix + statement).replace("\n", "\r\n").encode()
        rtl.write_bytes(content)
        digest = sha256(content).hexdigest()
        artifact = project / ".sael/artifacts/ART-RTL.json"
        record = json.loads(artifact.read_text(encoding="utf8"))
        record["contentHash"] = digest
        artifact.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
        # Other anchors in the same trace still point to unchanged lines in the
        # new fixture revision. Keep their source identity consistent as well.
        for anchor_file in (project / ".sael/anchors").glob("*.json"):
            other = json.loads(anchor_file.read_text(encoding="utf8"))
            if other.get("artifact") == "ART-RTL":
                other["snapshot"]["contentHash"] = digest
                anchor_file.write_text(json.dumps(other, ensure_ascii=False, indent=2), encoding="utf8")
        anchor = project / ".sael/anchors/ANC-RTL-RD-DATA.json"
        record = json.loads(anchor.read_text(encoding="utf8"))
        record["snapshot"]["contentHash"] = digest
        span = record["snapshot"]["span"]
        span["startColumn"] = len(prefix) + 1
        span["endColumn"] = span["startColumn"] + len(statement)
        anchor.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
        from source_index import open_source
        source = open_source(rtl)
        assert source.range_text(50, span["startColumn"], 50, span["endColumn"]) == statement
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            model = server.state.versions[0]
            assert "ANC-RTL-RD-DATA" in model.resolved
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#spec .raw").first.wait_for()
                    page.locator("#rtl .row").first.wait_for()
                    page.locator("#jump").select_option("REQ-FIFO-001")
                    # The RD-DATA range is the second range in this fixture trace.
                    target = page.locator('#links button').filter(has_text="2/4")
                    expect(target).to_be_enabled()
                    target.click()
                    panel = page.locator("#rtl").locator("..").locator(".linked-column-panel")
                    expect(panel).to_be_visible(timeout=15000)
                    expect(panel.locator("mark")).to_have_text(statement)
                    # A real rendered UTF-16 selection must map to the same
                    # code-point columns as the reindexed CRLF source.
                    row = page.locator('#rtl [data-source-line="50"]')
                    expect(row).to_be_attached()
                    selected = row.evaluate("""async row => {
                      const {sourceSelectionPoint}=await import('/features/spec-rtl/pointer-source-range.mjs')
                      const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
                      let node
                      while((node=walker.nextNode()) && !node.data.includes('信号🙂')) {}
                      if(!node)throw Error('Unicode source node missing')
                      const start=node.data.indexOf('🙂'), range=document.createRange()
                      range.setStart(node,start);range.setEnd(node,start+2)
                      const left=sourceSelectionPoint(range.startContainer,range.startOffset)
                      const right=sourceSelectionPoint(range.endContainer,range.endOffset,'end')
                      const split=sourceSelectionPoint(node,start+1)
                      return {text:range.toString(),start:left?.column,end:right?.column,split}
                    }""")
                    first = len("        /*信号") + 1
                    assert selected == dict(text="🙂", start=first, end=first + 1, split=None), selected
                    assert source.range_text(50, first, 50, first + 1) == "🙂"
                    offset = source.byte_offset(50, first)
                    assert content[offset:offset + 4] == "🙂".encode("utf8")
                    page.locator("#swap").click()
                    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                    expect(panel.locator("mark")).to_have_text(statement)
                    page.locator("#swap").click()
                    more = page.locator('#rtl [data-column-line="50"]')
                    more.click()
                    dialog = page.locator("dialog[open]").filter(has=page.locator("pre"))
                    expect(dialog.locator("mark")).to_have_text(statement)
                    assert int(dialog.locator("input").input_value()) > 4096
                    # Reindex the actual changed source without rewriting its
                    # anchors. The unique range must relocate by one CRLF line.
                    rtl.write_bytes("// 再索引🙂\r\n".encode("utf8") + content)
                    server.state.refresh(verify=True)
                    updated = server.state.versions[0]
                    anchor_id = "ANC-RTL-RD-DATA"
                    assert updated.snapshot_id != model.snapshot_id
                    assert anchor_id in updated.resolved
                    moved = updated.anchor_spans[anchor_id]
                    assert moved["startLine"] == 51
                    assert moved["startColumn"] == span["startColumn"]
                    assert updated.sources["ART-RTL"].range_text(
                        moved["startLine"], moved["startColumn"],
                        moved["endLine"], moved["endColumn"]) == statement
                    page.reload()
                    page.locator("#jump").select_option("REQ-FIFO-001")
                    expect(page.locator('#links button').filter(has_text="2/4")).to_be_enabled()
                    page.locator('#links button').filter(has_text="2/4").click()
                    expect(page.locator("#rtl [data-source-line='51']")).to_be_attached()
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("AT-021: long Japanese/emoji CRLF linked range and column viewer")


if __name__ == "__main__":
    main()

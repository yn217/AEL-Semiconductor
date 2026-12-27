"""Focused browser smoke for hierarchy signal comparison against a local RTL fixture."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "l2"
        shutil.copytree(ROOT / "examples/l2_mshr", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        # Use an explicit continuous assignment so the L1 write index can find it.
        source = project / "rtl/l2_mshr.sv"
        text = source.read_text(encoding="utf-8")
        old = "wire [LINE_W-1:0] req_line = req_addr[ADDR_W-1:OFFSET_W];"
        assert old in text
        source.write_text(text.replace(old, "wire [LINE_W-1:0] req_line; assign req_line = req_addr[ADDR_W-1:OFFSET_W];"),
                          encoding="utf-8")
        artifact = project / ".sael/artifacts/ART-RTL-TOP.json"
        record = json.loads(artifact.read_text(encoding="utf-8"))
        record["contentHash"] = hashlib.sha256(source.read_bytes()).hexdigest()
        artifact.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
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
                        page = browser.new_page(viewport={"width": 1440, "height": 900})
                        errors = []
                        failed_assets = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.on("response", lambda response: failed_assets.append(response.url)
                                if response.status >= 400 and not response.url.endswith("/favicon.ico") else None)
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        # Mount the same hierarchy component used by the workbench.
                        page.evaluate("""async () => {
                          const snapshot=await (await fetch('/api/snapshot')).json()
                          const {setupHierarchy}=await import('/components/hierarchy.js')
                          const panel=document.createElement('section')
                          panel.id='signal-smoke'
                          const launch=document.createElement('button')
                          launch.dataset.exploreModule='l2_mshr'
                          launch.textContent='階層を取得'
                          const explorer=document.createElement('div')
                          explorer.className='hierarchy-explorer'
                          panel.append(launch,explorer);document.body.prepend(panel)
                          setupHierarchy(panel,snapshot.snapshotId,snapshot.session,
                            (artifact,line)=>{panel.dataset.jump=artifact+':'+line})
                          launch.click()
                        }""")
                        panel = page.locator("#signal-smoke")
                        panel.locator("details").filter(has_text="u_req_ctrl").first.locator("summary").click()
                        row = panel.locator("div").filter(has_text=re.compile(r"^req_line ="))
                        page.set_default_timeout(5000)
                        row.get_by_role("button", name="接続先").click()
                        compare = row.get_by_role("button", name="親モジュールの仕様と照合").first
                        compare.click()
                        expect(panel.get_by_text("l2_mshr.req_line · RTL代入", exact=False).first).to_be_visible()
                        jump = panel.get_by_role("button", name="RTL L", exact=False).first
                        expect(jump).to_be_visible()
                        jump.click()
                        assert panel.get_attribute("data-jump").startswith("ART-RTL-TOP:")
                        assert not errors, errors
                        assert not failed_assets, failed_assets
                    finally:
                        browser.close()
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()

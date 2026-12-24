"""Focused local-file report inspection in the interaction workbench."""
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        model = server.state.versions[0]
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("details:has(#interaction-preview-open) > summary").click()
                    page.locator("#interaction-preview-open").click()
                    dialog = page.get_by_role("dialog", name="動作組合せ候補")
                    dialog.get_by_text("構造化候補の検証レポート").click()
                    report = dict(snapshotId=model.snapshot_id, profileId=model.profile, inputDigest="a"*64,
                                  catalogErrors={}, duplicateCandidates=[],
                                  cases=[dict(id="IC-TEST", semanticKey="ICKEY-1:"+"b"*64, issues=[])])
                    def upload():
                        dialog.locator("[data-report-file]").set_input_files(dict(
                            name="report.json", mimeType="application/json",
                            buffer=json.dumps({"data": report}).encode()))
                    upload()
                    expect(dialog.locator("[data-report]")).to_contain_text("IC-TEST")
                    report["snapshotId"] = "old"
                    upload()
                    expect(dialog.locator("[data-report]")).to_contain_text("旧版")
                    expect(dialog.locator("[data-report]")).not_to_contain_text("IC-TEST")
                    dialog.locator("[data-close]").click()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

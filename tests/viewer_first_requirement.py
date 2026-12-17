"""Bootstrap a source-only project and register its first requirement."""
from pathlib import Path
from threading import Thread
import subprocess
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    project = Path(tmp)
    (project / "spec.md").write_text("Enable controls the output.\n", encoding="utf8")
    (project / "gate.sv").write_text("module gate; endmodule\n", encoding="utf8")
    subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", tmp,
                    "--spec", "spec.md", "--rtl", "gate.sv", "--no-requirements"],
                   cwd=ROOT, check=True, capture_output=True)
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = project
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("body > header strong")).to_have_text("gate")
            expect(page.locator("body > header em")).to_be_hidden()
            expect(page).to_have_title("SAEL · gate")
            page.locator('#spec [name="range"]').fill("1:1-1:7")
            page.locator('#spec button').click()
            dialog = page.locator("#manual-requirement-dialog")
            expect(dialog).to_be_visible()
            for name, value in {"id":"REQ-FIRST", "title":"Enable", "condition":"default",
                                "reason":"Initial source review"}.items():
                dialog.locator(f'[name="{name}"]').fill(value)
            dialog.locator('[name="scope"]').select_option("informative")
            dialog.locator("[data-preview]").click()
            dialog.locator("[data-confirm]").check()
            dialog.locator("[data-save]").click()
            page.locator('#jump option[value="REQ-FIRST"]').wait_for(state="attached", timeout=20000)
            assert (project / ".sael/requirements/REQ-FIRST/REQ-FIRST.json").is_file()
        finally:
            browser.close()
            server.shutdown()

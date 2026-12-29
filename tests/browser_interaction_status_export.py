"""OPC-AT-10/11: keyboard filters and independent interaction CSV/JSON exports."""
import csv
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import shutil
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    output = ROOT / "evidence/browser/interaction-status-export"
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "project",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        preview = project / "analysis/interaction-preview.json"
        fixture = json.loads(preview.read_text(encoding="utf8"))
        fixture["cases"][1]["expectations"][0]["value"] = ""
        preview.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.add_init_script("""(() => {
                  window.exports=[];
                  window.showSaveFilePicker=async()=>({createWritable:async()=>{
                    const record={chunks:[],closed:false};window.exports.push(record);
                    return {write:async chunk=>record.chunks.push(chunk),
                      close:async()=>{record.closed=true},abort:async()=>{}}
                  }})
                })()""")
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                def open_dialog():
                    page.locator("details:has(#interaction-preview-open) > summary").click()
                    page.locator("#interaction-preview-open").click()
                    return page.get_by_role("dialog", name="動作組合せ候補")
                dialog = open_dialog()
                expect(dialog.locator("[data-matrix] button").first).to_be_attached(timeout=30000)
                selection = dialog.locator("[data-execution]")
                expect(selection).to_have_value("all")
                selection.focus()
                selection.press("Home")
                selection.press("ArrowDown")
                selection.press("ArrowDown")
                selection.press("Enter")
                expect(selection).to_have_value("not_run")
                dialog.locator('[data-kind="before"]').click()
                dialog.locator("[data-gaps]").check()
                cell = dialog.locator('[data-left="READ"][data-right="WRITE"]')
                expect(cell).to_be_enabled(timeout=30000)
                cell.click()
                dialog.locator("[data-export-json]").click()
                expect(dialog.locator("p[role=status]:not([data-bundle-status])")).to_contain_text("件を出力しました")
                data = json.loads(page.evaluate("window.exports[0].chunks.join('')"))
                assert data["gapsOnly"] and data["scope"]["execution"] == "not_run"
                assert data["count"] > 0 and data["count"] == len(data["cases"])
                assert all(c["specificationGaps"] and c["status"]["execution"] == "not_run"
                           for c in data["cases"])
                assert all(set(c["status"]) == {"specification", "plan", "execution"} for c in data["cases"])
                dialog.locator("[data-export-csv]").click()
                page.wait_for_function("window.exports[1]?.closed")
                csv_rows = list(csv.DictReader(io.StringIO(page.evaluate("window.exports[1].chunks.join('')"))))
                assert [r["case_id"] for r in csv_rows] == [c["id"] for c in data["cases"]]
                assert all(r["execution_state"] == "not_run" for r in csv_rows)
                page.screenshot(path=str(output / "dark.png"))
                dialog.locator("[data-close]").click()
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                dialog = open_dialog()
                dialog.locator("[data-execution]").select_option("not_run")
                dialog.locator('[data-kind="before"]').click()
                dialog.locator("[data-gaps]").check()
                expect(dialog.locator('[data-left="READ"][data-right="WRITE"]')).to_be_enabled(timeout=30000)
                page.screenshot(path=str(output / "light.png"))
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)
    print("Interaction status and export browser checks passed.")


if __name__ == "__main__":
    main()

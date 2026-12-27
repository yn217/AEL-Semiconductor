"""Exercise evidence freshness in the AXI Workbench using isolated test vectors."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from oracles.test_axi_write_arbiter_oracle_evidence import AxiWriteArbiterOracleEvidence, gold_events


def main():
    fixture = AxiWriteArbiterOracleEvidence()
    fixture.setUp()
    try:
        # These fixture sources are declared LF in .gitattributes. A pre-existing
        # Windows checkout can retain CRLF after the attribute was introduced.
        for glob in ("specs/*.md", "rtl/*.sv", "verif/*.sv"):
            for source in fixture.root.glob(glob):
                source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
        config_path = fixture.root / "sael.project.yaml"
        config = json.loads(config_path.read_text("utf8"))
        config["profiles"].append(dict(config["profiles"][0], id="alternate"))
        config_path.write_text(json.dumps(config), encoding="utf8")
        result = fixture.import_manifest(fixture.record_oracle("CURRENT", gold_events()))
        assert result.returncode == 0, (result.stdout + result.stderr, fixture.loader.load(fixture.root).diagnostics[:8])
        folder = fixture.root / ".sael/evidence"
        def run_path(name):
            return folder / (sha256(("oracle-" + name).encode()).hexdigest() + ".json")
        current = json.loads(run_path("CURRENT").read_text("utf8"))
        for name in ("OLD", "DEMO", "OTHER"):
            run = copy.deepcopy(current)
            run.update(id="EV-" + name, runId="oracle-" + name)
            if name == "OLD":
                run["inputs"]["rtlDigest"] = "f" * 64
            elif name == "DEMO":
                run["provenance"] = "synthetic"
            else:
                run["profileId"] = "alternate"
            run_path(name).write_text(json.dumps(run), encoding="utf8")
        model = fixture.loader.load(fixture.root)
        assert {key: model.runs[key] for key in ("EV-CURRENT", "EV-OLD", "EV-DEMO", "EV-OTHER")} == {
            "EV-CURRENT": "current", "EV-OLD": "stale", "EV-DEMO": "demo", "EV-OTHER": "other_profile"}
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = fixture.root
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('#jump').select_option("REQ-AWA-002")
                page.locator('#right-kind').select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option("VP-AWA-02")
                rows = page.locator(".compare-evidence .checkpoint-evidence-row")
                expect(page.locator(".compare-evidence strong").first).to_contain_text("PASS")
                expect(rows.filter(has_text="oracle-CURRENT")).to_contain_text("現行")
                expect(rows.filter(has_text="oracle-OLD")).to_contain_text("旧版")
                expect(rows.filter(has_text="oracle-DEMO")).to_contain_text("DEMO")
                expect(rows.filter(has_text="oracle-OTHER")).to_have_count(0)
                # Removing the sole current run leaves only non-current records.
                run_path("CURRENT").unlink()
                server.state.refresh()
                assert fixture.loader.load(fixture.root).execution.get("REQ-AWA-002") != "pass"
                page.reload()
                page.locator('#jump').select_option("REQ-AWA-002")
                page.locator('#right-kind').select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option("VP-AWA-02")
                expect(page.locator(".compare-evidence strong")).to_contain_text("旧版")
                expect(page.locator(".checkpoint-evidence-row").filter(has_text="oracle-CURRENT")).to_have_count(0)
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()

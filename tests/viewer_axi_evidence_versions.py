"""Exercise evidence freshness in the AXI Workbench using isolated test vectors."""
import argparse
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
from oracles.test_axi_write_arbiter_oracle_evidence import AxiWriteArbiterOracleEvidence, oracle


def fx03_fx04_events(fault=False):
    """Independent port observations for arbitration, stalls, LAST and B routing."""
    aw = dict(id=1, addr=0x1000, len=0)
    other = dict(id=2, addr=0x2000, len=0)
    beat = dict(data=0xB, last=1)
    other_beat = dict(data=0xC, last=1)
    return [
        oracle.edge(s_awvalid=[1, 1], s_awready=[1, 0], s_aw=[aw, other]),
        oracle.edge(m_awvalid=1, m_aw=aw),
        oracle.edge(m_awvalid=1, m_aw=aw, m_awready=1),
        oracle.edge(s_wvalid=[1, 1], s_w=[beat, other_beat], m_wvalid=1, m_w=beat),
        oracle.edge(s_wvalid=[1, 1], s_w=[beat, other_beat], m_wvalid=1, m_w=beat,
                    m_wready=1, s_wready=[1, int(fault)]),
        oracle.edge(m_bvalid=1, m_bid=1, m_bresp=2, s_bvalid=[1, 0], s_bid=1, s_bresp=2),
        oracle.edge(m_bvalid=1, m_bid=1, m_bresp=2, s_bvalid=[1, 0], s_bid=1,
                    s_bresp=0 if fault else 2, s_bready=[1, 0], m_bready=1),
        oracle.edge(s_awvalid=[0, 1], s_awready=[0, 1], s_aw=[None, other]),
    ]


CASES = (("REQ-AWA-001", "VP-AWA-01"), ("REQ-AWA-002", "VP-AWA-02"),
         ("REQ-AWA-003", "VP-AWA-04"), ("REQ-AWA-004", "VP-AWA-05"),
         ("REQ-AWA-005", "VP-AWA-06"), ("REQ-AWA-005", "VP-AWA-07"))


def check_imported_project(project):
    """Inspect a project produced by run_axi_write_arbiter_workbench.py."""
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = project
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            for requirement, pattern in CASES:
                page.locator("#jump").select_option(requirement)
                page.locator("#right-kind").select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(pattern)
                expect(page.locator(".compare-evidence strong").first).to_contain_text("PASS")
                expect(page.locator(".checkpoint-evidence-row").filter(has_text="awa-")).to_contain_text("現行")
        finally:
            browser.close()
            server.shutdown()
            thread.join()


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
        unexecuted = fixture.loader.load(fixture.root)
        for requirement, _ in CASES:
            assert unexecuted.execution.get(requirement, "not_run") == "not_run"
        result = fixture.import_manifest(fixture.record_oracle("CURRENT", fx03_fx04_events()))
        assert result.returncode == 0, (result.stdout + result.stderr, fixture.loader.load(fixture.root).diagnostics[:8])
        folder = fixture.root / ".sael/evidence"
        def run_path(name):
            return folder / (sha256(("oracle-" + name).encode()).hexdigest() + ".json")
        current = json.loads(run_path("CURRENT").read_text("utf8"))
        for name in ("OLD", "DEMO", "OTHER"):
            run = copy.deepcopy(current)
            run.update(id="EV-" + name, runId="oracle-" + name)
            for item in run["results"]:
                item["status"] = "fail"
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
                rows = page.locator(".compare-evidence .checkpoint-evidence-row")
                for requirement, pattern in CASES:
                    page.locator('#jump').select_option(requirement)
                    page.locator('#right-kind').select_option("evidence")
                    page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(pattern)
                    expect(page.locator(".compare-evidence strong").first).to_contain_text("PASS")
                    expect(rows.filter(has_text="oracle-CURRENT")).to_contain_text("現行")
                    expect(rows.filter(has_text="oracle-OLD")).to_contain_text("旧版")
                    expect(rows.filter(has_text="oracle-DEMO")).to_contain_text("DEMO")
                    expect(rows.filter(has_text="oracle-OTHER")).to_contain_text("別Profile")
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
                # A real oracle failure in an isolated control must surface as FAIL.
                for path in folder.glob("*.json"):
                    path.unlink()
                result = fixture.import_manifest(fixture.record_oracle("FAULT", fx03_fx04_events(fault=True)))
                assert result.returncode == 0, result.stdout + result.stderr
                server.state.refresh()
                page.reload()
                for requirement, pattern in (("REQ-AWA-003", "VP-AWA-04"), ("REQ-AWA-005", "VP-AWA-07")):
                    page.locator('#jump').select_option(requirement)
                    page.locator('#right-kind').select_option("evidence")
                    page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(pattern)
                    expect(page.locator(".compare-evidence strong").first).to_contain_text("FAIL")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="Inspect a project with imported RTL evidence")
    args = parser.parse_args()
    if args.project:
        check_imported_project(args.project)
    else:
        main()

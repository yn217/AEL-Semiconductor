"""Workbench regression for L2 trace navigation and versioned fixture results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import serve
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_l2_mshr_fixture import L2MshrVersionedEvidence
from run_l2_mshr_directed import EXPECTED, TB, run_directed, source_hashes
from viewer_helpers import enable_follow, show_candidate


def install_bundle(fixture, bundle):
    """Import real directed results into the isolated Workbench project."""
    if bundle["sourceHashes"] != source_hashes(fixture.root):
        raise ValueError("RTL differs from the simulated sources")
    if bundle["testbenchHash"] != sha256(TB.read_bytes().replace(b"\r\n", b"\n")).hexdigest():
        raise ValueError("Testbench differs from the simulated testbench")
    checks = re.findall(r"^CHECK (VP-MSHR-\d+) (CP-\d+) (PASS)$", bundle["output"], re.M)
    if checks != EXPECTED or checks != [tuple(row) for row in bundle["checks"]]:
        raise ValueError("Incomplete directed RTL results")
    log = bundle["output"].encode("utf8")
    (fixture.root / "verif/directed-merge.log").write_bytes(log)
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-DIRECTED-MERGE", title="Directed merge RTL log",
                    revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                    path="verif/directed-merge.log", contentHash=sha256(log).hexdigest(), profiles=["default"])
    (fixture.root / ".sael/artifacts/ART-DIRECTED-MERGE.json").write_text(json.dumps(artifact), encoding="utf8")
    fixture.digests = evidence.input_digests(fixture.load())

    def publish(name, selected):
        results = [dict(patternId=vp, checkpointId=cp, artifactId=artifact["id"],
                        reason="Directed RTL check passed", status="pass") for vp, cp, _ in selected]
        run = fixture.run_record(name, results=results, tool=dict(name="Verilator", version=bundle["toolVersion"]),
                                 startedAt=bundle["startedAt"], endedAt=bundle["endedAt"],
                                 artifacts=[artifact["id"]])
        command = ["python", "-B", "tests/run_l2_mshr_directed.py"]
        run["inputs"]["commandDigest"] = sha256(json.dumps(command, separators=(",", ":")).encode()).hexdigest()
        manifest = fixture.root.parent / (name + ".json")
        manifest.write_text(json.dumps(run), encoding="utf8")
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "--project", str(fixture.root),
                        "--format", "json", "evidence", "import", str(manifest)],
                       capture_output=True, text=True, encoding="utf8", check=True, timeout=120)
        return fixture.root / ".sael/evidence" / (sha256(("run-" + name).encode()).hexdigest() + ".json")

    return checks, publish


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, help="Bundle emitted by run_l2_mshr_directed.py")
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf8")) if args.bundle else run_directed()
    fixture = L2MshrVersionedEvidence()
    fixture.setUp()
    try:
        for glob in ("specs/*.md", "rtl/*.sv", "verif/*.sv"):
            for source in fixture.root.glob(glob):
                source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
        checks, publish = install_bundle(fixture, bundle)
        partial = publish("PARTIAL", checks[:1])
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
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("未完了")
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#spec [data-source-line]").first).to_be_attached()
                expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                for path, kind in (("rtl/l2_mshr_req_ctrl.sv", "rtl"), ("rtl/l2_mshr_table.sv", "rtl"),
                                   ("verif/l2_mshr_sva.sv", "sva"),
                                   ("verif/l2_mshr_merge_boundaries_tb.sv", "test")):
                    filename = path.split("/")[-1]
                    page.locator("#artifact-tabs").get_by_role("button", name="＋ ファイル").click()
                    dialog = page.get_by_role("dialog", name="比較ファイルを開く")
                    dialog.get_by_role("searchbox").fill(filename)
                    dialog.get_by_role("button", name=f"{path} · {kind}").click()
                    expect(page.locator("#right-file")).to_contain_text(filename)
                    expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                page.locator("#artifact-tabs").get_by_role("tab", name="追従表示").click()
                page.locator("#right-kind").select_option("evidence")
                expect(page.locator(".compare-evidence strong").first).to_contain_text("PASS")
                partial.unlink()
                complete = publish("COMPLETE", checks)
                fixture.place(fixture.old("OLD", status="fail"))
                fixture.place(fixture.run_record("ALT", "fail", profileId="alt"))
                fixture.place(fixture.run_record("DEMO", "fail", provenance="synthetic"))
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("合格")
                page.locator("#right-kind").select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(fixture.VP)
                rows = page.locator(".compare-evidence .checkpoint-evidence-row")
                expect(rows.filter(has_text="run-COMPLETE")).to_contain_text("現行")
                expect(rows.filter(has_text="run-OLD")).to_contain_text("旧版")
                expect(rows.filter(has_text="run-DEMO")).to_contain_text("DEMO")
                # Other-profile records may be displayed for audit, but cannot
                # contribute to the current requirement's PASS.
                expect(rows.filter(has_text="run-ALT")).to_contain_text("別Profile")
                assert page.locator("#jump").input_value() == fixture.REQ
                # Deliberately inject a failing current record in the isolated project.
                failed = json.loads(complete.read_text(encoding="utf8"))
                failed["results"][0]["status"] = "fail"
                complete.write_text(json.dumps(failed), encoding="utf8")
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("失敗")
                complete.unlink()
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("版不一致")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()

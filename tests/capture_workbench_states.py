"""Capture status rendering with isolated, explicitly simulated DEMO inputs."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import serve


def main():
    out = ROOT / ".sael-cache/ui-evidence/status"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(folder) / "demo",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        log = project / "verif/ui-fixture.log"
        log.write_text("Simulated UI status fixture. No EDA was run.\n", encoding="utf8")
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-UI-FIXTURE",
            title="Simulated UI fixture", revision=1, lifecycle="draft", owner="test",
            artifactKind="log", path="verif/ui-fixture.log",
            contentHash=hashlib.sha256(log.read_bytes()).hexdigest(), profiles=["default"])
        (project / ".sael/artifacts/ART-UI-FIXTURE.json").write_text(json.dumps(artifact), "utf8")
        initial = model_loader.load(project)
        inputs = dict(evidence.input_digests(initial), commandDigest="0" * 64)
        for label, pattern, status, stale in (
            ("FAIL", "VP-FIFO-003-01", "fail", False),
            ("STALE", "VP-FIFO-001-01", "pass", True),
        ):
            run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-UI-" + label,
                revision=1, lifecycle="draft", owner="test", title="Simulated " + label,
                runId="ui-fixture-" + label, profileId="default",
                tool=dict(name="UI fixture simulator", version="1"), seed=1,
                startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                provenance="imported", artifacts=["ART-UI-FIXTURE"],
                results=[dict(patternId=pattern, checkpointId="CP-01",
                    artifactId="ART-UI-FIXTURE", status=status, reason="Simulated UI test")],
                inputs=dict(inputs, **({"rtlDigest": "1" * 64} if stale else {})))
            path = Path(folder) / (label + ".json")
            path.write_text(json.dumps(run), "utf8")
            evidence.import_manifest(model_loader.load(project), path, False)
        model = model_loader.load(project, full=True)
        assert model.runs["EV-UI-FAIL"] == "current"
        assert model.runs["EV-UI-STALE"] == "stale"
        # Simulate an omitted obligation in the in-memory UI fixture.
        missing = next(x for x in model.by_kind["VerificationObligation"]
                       if x["requirementId"] not in {"REQ-FIFO-003-A", "REQ-FIFO-001"}
                       and model.records[x["requirementId"]]["verificationScope"] == "leaf")
        removed = [x for x in model.by_kind["VerificationObligation"]
                   if (x["requirementId"], x["acceptanceId"]) ==
                      (missing["requirementId"], missing["acceptanceId"])]
        for item in removed:
            model.records.pop(item["id"])
            model.by_kind["VerificationObligation"].remove(item)
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.publish(model)
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                for theme in ("dark", "light"):
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
                    if theme == "light":
                        page.locator("#theme").click()
                    page.locator("#matrix-open").click()
                    for label in ("義務未登録", "FAIL 記録"):
                        page.locator("#matrix select").select_option(label=label)
                        expect(page.locator("#matrix tbody tr").first).to_be_visible()
                        page.screenshot(path=str(out / f"{theme}-{label.split()[0]}.png"))
                    page.locator("#matrix select").select_option(index=0)
                    checkpoint = model.records["VP-FIFO-001-01"]["expected"][0]
                    requirement = model.records[checkpoint["obligationRefs"][0]]["requirementId"]
                    page.locator("#matrix input[type=search]").fill(
                        requirement)
                    expect(page.locator("#matrix tbody tr").filter(has_text="stale").first).to_be_visible()
                    page.screenshot(path=str(out / f"{theme}-stale.png"))
                    page.close()
            finally:
                browser.close()
                server.shutdown()
    (out / "README.txt").write_text(
        "DEMO FIFO UI fixture. All evidence statuses are simulated; no EDA was run.\n", "utf8")


if __name__ == "__main__":
    main()

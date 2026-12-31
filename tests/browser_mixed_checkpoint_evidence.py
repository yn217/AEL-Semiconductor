"""C17: inspect mixed checkpoint states in a real browser using an isolated fixture."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import serve


def fixture(folder):
    project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "project",
                              ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
    config_path = project / "sael.project.yaml"
    config = json.loads(config_path.read_text(encoding="utf8"))
    config["profiles"].append(dict(config["profiles"][0], id="other"))
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf8")
    log = project / "verif/mixed-ui-fixture.log"
    log.write_text("Synthetic UI fixture. No simulator was executed.\n", encoding="utf8")
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-MIXED-UI",
                    title="Mixed UI fixture", revision=1, lifecycle="draft", owner="test",
                    artifactKind="log", path="verif/mixed-ui-fixture.log",
                    contentHash=hashlib.sha256(log.read_bytes()).hexdigest(), profiles=["default", "other"])
    (project / ".sael/artifacts/ART-MIXED-UI.json").write_text(json.dumps(artifact), encoding="utf8")
    model = model_loader.load(project)
    inputs = dict(evidence.input_digests(model), commandDigest="0" * 64)
    cases = [
        ("CURRENT", "default", "imported", inputs, [("CP-01", "pass"), ("CP-02", "fail"), ("CP-03", "not_run")]),
        ("OLD", "default", "imported", dict(inputs, rtlDigest="1" * 64), [("CP-04", "pass")]),
        ("DEMO", "default", "synthetic", inputs, [("CP-05", "pass")]),
        ("OTHER", "other", "imported", inputs, [("CP-01", "pass")]),
    ]
    dest = project / ".sael/evidence"
    dest.mkdir(exist_ok=True)
    for name, profile, provenance, digests, results in cases:
        run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-MIX-" + name,
                   revision=1, lifecycle="draft", owner="test", title="UI fixture " + name,
                   runId="mixed-" + name, profileId=profile, provenance=provenance,
                   tool=dict(name="UI fixture", version="1"), seed=1,
                   startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                   artifacts=["ART-MIXED-UI"], inputs=digests,
                   results=[dict(patternId="VP-FIFO-003-03", checkpointId=cp,
                                 artifactId="ART-MIXED-UI", status=status,
                                 reason="Simulated UI state") for cp, status in results])
        model_loader.validate(run)
        (dest / (name + ".json")).write_text(json.dumps(run), encoding="utf8")
    return project


def main():
    output = Path(os.environ.get("SAEL_UI_EVIDENCE", ROOT / "evidence/browser/mixed-checkpoint-evidence"))
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder, sync_playwright() as playwright:
        project = fixture(folder)
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            model = server.state.refresh()
            assert model.runs["EV-MIX-CURRENT"] == "current", model.runs
            assert model.runs["EV-MIX-OLD"] == "stale", model.runs
            assert model.runs["EV-MIX-DEMO"] == "demo", model.runs
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 2560, "height": 1440})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
                page.locator("#jump").select_option("REQ-FIFO-003-A")
                page.locator("#right-kind").select_option("pattern")
                page.locator('#verification .pattern-index button[data-id="VP-FIFO-003-03"]').click()
                card = page.locator('#verification .pattern-card[data-id="VP-FIFO-003-03"]')
                for cp, label in (("CP-01", "PASS"), ("CP-02", "FAIL"), ("CP-03", "未実行"),
                                  ("CP-04", "旧版"), ("CP-05", "DEMO")):
                    button = card.locator(f'[data-checkpoint-evidence="{cp}"]')
                    button.click()
                    expect(button.locator("+ .checkpoint-evidence strong")).to_have_text(
                        re.compile(r"^チェックポイント記録 · " + re.escape(label) + r"(?: · .*)?$"))
                    if cp == "CP-01":
                        expect(button.locator("+ .checkpoint-evidence")).to_contain_text("別Profile")
                        page.screenshot(path=str(output / "dark-profile-detail.png"))
                expect(card.locator('[data-checkpoint-evidence="CP-01"] + .checkpoint-evidence')).to_contain_text("別Profile")
                for cp, label in (("CP-01", "PASS"), ("CP-02", "FAIL"), ("CP-03", "未実行"),
                                  ("CP-04", "旧版"), ("CP-05", "DEMO")):
                    button = card.locator(f'[data-checkpoint-evidence="{cp}"]')
                    button.click()
                    expect(button).to_have_text(re.compile(r"^チェックポイント記録 · " + re.escape(label) +
                        r"(?: · .*)?" + (r" · 別Profileあり" if cp == "CP-01" else "") + r"$"))
                card.locator('[data-checkpoint-evidence="CP-01"]').scroll_into_view_if_needed()
                page.screenshot(path=str(output / "dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(output / "light.png"))
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)
    print("C17 mixed checkpoint browser check passed (simulated evidence).")


if __name__ == "__main__":
    main()

"""Check reported coverage is separate from execution PASS in the matrix."""
import hashlib
import json
from pathlib import Path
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


def main():
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fifo",
                                 ignore=shutil.ignore_patterns(".sael-cache"))
        content = b"fifo_cg 3/4\n"
        (project / "verif/coverage.txt").write_bytes(content)
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-COV", title="Coverage", revision=1,
                        lifecycle="draft", owner="fixture", artifactKind="coverage",
                        path="verif/coverage.txt", contentHash=hashlib.sha256(content).hexdigest(),
                        profiles=["default"])
        (project / ".sael/artifacts/ART-COV.json").write_text(json.dumps(artifact), "utf8")
        model = model_loader.load(project)
        run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-COV", title="Imported coverage",
                   revision=1, lifecycle="draft", owner="fixture", profileId=model.profile,
                   runId="RUN-COV", tool=dict(name="fixture", version="1"), seed=None,
                   startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                   provenance="imported", artifacts=["ART-COV"], results=[],
                   inputs=dict(evidence.input_digests(model), commandDigest="0"*64),
                   coverageMeasurements=[dict(id="COV-01", requirementId="REQ-FIFO-003-A",
                       artifactId="ART-COV", contentHash=artifact["contentHash"],
                       metric="fifo_cg", covered=3, total=4)])
        (project / ".sael/EV-COV.json").write_text(json.dumps(run), "utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            assert server.state.versions[0].runs["EV-COV"] == "current"
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('details:has(#matrix-open) > summary').click()
                page.locator("#matrix-open").click()
                page.get_by_role("button", name="実測 Coverage · 1 件").click()
                dialog = page.get_by_role("dialog", name="実測機能カバレッジ")
                expect(dialog).to_contain_text("fifo_cg · 3/4 (75%)")
                expect(dialog).to_contain_text("RUN-COV")
                dialog.get_by_role("button", name="bin 詳細 · ART-COV").click()
                expect(dialog.locator("[data-functional-coverage] [role=status]")).to_contain_text("Not a functional coverage")
                expect(dialog.locator("[data-functional-coverage] button[data-group]")).to_have_count(0)
                expect(dialog).to_contain_text("fifo_cg · 3/4 (75%)")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()

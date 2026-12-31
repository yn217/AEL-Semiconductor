"""Focused browser check of the local RTL semantic comparison."""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
import model_loader
import reviews
from sael.verification import evidence


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        # Synthetic evidence is deliberately visible as demo, never as a current PASS.
        log = b"fixture checkpoint only\n"
        (project / "verif/semantic-fixture.log").write_bytes(log)
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-SEMANTIC-LOG", title="Fixture log",
                        revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                        path="verif/semantic-fixture.log", contentHash=hashlib.sha256(log).hexdigest(),
                        profiles=["default"])
        (project / ".sael/artifacts/ART-SEMANTIC-LOG.json").write_text(json.dumps(artifact), encoding="utf8")
        initial = model_loader.load(project)
        manifest = dict(schemaVersion=1, kind="EvidenceRun", id="EV-SEMANTIC", revision=1, title="Fixture",
                        owner="fixture", lifecycle="draft", runId="semantic-fixture", profileId="default",
                        tool=dict(name="fixture", version="1"), seed=1, provenance="synthetic",
                        startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                        artifacts=["ART-SEMANTIC-LOG"], inputs=dict(evidence.input_digests(initial), commandDigest="0"*64),
                        results=[dict(patternId="VP-FIFO-003-01", checkpointId="CP-01",
                                      status="pass", artifactId="ART-SEMANTIC-LOG", reason="Fixture only")])
        manifest_path = Path(tmp) / "evidence.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf8")
        evidence.import_manifest(initial, manifest_path, False)
        # Simulated reviewer approval exists only in the isolated test fixture.
        model = model_loader.load(project)
        reviews.write(project, model, "/api/v1/reviews", dict(expectedSnapshotId=model.snapshot_id,
            profileId=model.profile, targetId="TR-RTL-003-A", targetDigest=model.target_digest("TR-RTL-003-A"),
            decision="approved", reason="Isolated browser test fixture"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                button = page.locator("#rtl-semantic-review-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="RTL 意味レビュー")
                dialog.locator("[data-trace]").fill("TR-RTL-003-A")
                dialog.locator("[data-instance]").fill("top.u_fifo")
                dialog.locator("[data-open] button").click()
                expect(dialog.locator("[data-spec] pre")).not_to_have_text("取得中…", timeout=15000)
                expect(dialog.locator("[data-rtl] > pre")).not_to_have_text("取得中…", timeout=15000)
                try:
                    expect(dialog.locator("[data-status]")).to_contain_text("LINKED")
                except AssertionError:
                    print("SEMANTIC STATUS", ascii(dialog.locator("[data-status]").inner_text()))
                    raise
                expect(dialog.locator("[data-rtl]")).to_contain_text("UNKNOWN")
                expect(dialog.locator('[data-state] option[value="MATCH"]')).to_be_disabled()
                expect(dialog.locator("[data-save]")).to_be_disabled()
                expect(dialog.locator("[data-rtl] > pre")).not_to_contain_text("取得できません")
                execution = dialog.get_by_text("要求単位の実行証跡 · REQ-FIFO-003-A", exact=True)
                execution.click()
                dialog.get_by_role("button", name="チェックポイントを取得").click()
                checkpoint = dialog.get_by_text("VP-FIFO-003-01 / CP-01", exact=False)
                expect(checkpoint).to_be_visible()
                checkpoint.click()
                dialog.get_by_role("button", name="実行記録 1 件を表示").click()
                expect(dialog.locator("[data-status-axes] pre")).to_contain_text("demo")
                dialog.locator("[data-aspect]").select_option("guard")
                dialog.locator("[data-state]").select_option("PARTIAL")
                dialog.locator("[data-reason]").fill("Fixture guard comparison")
                dialog.locator("[data-confirm]").check()
                with page.expect_response(lambda r: r.url.endswith("/api/v1/rtl-semantic-review")
                                          and r.request.method == "POST") as response:
                    dialog.locator("[data-save]").click()
                assert response.value.status == 200
                expect(dialog.locator("[data-status]")).to_contain_text("記録しました", timeout=30000)
                expect(dialog.locator("[data-aspect]")).to_have_value("guard")
                expect(dialog.locator("[data-state]")).to_have_value("PARTIAL")
                expect(dialog.locator("[data-reason]")).to_have_value("Fixture guard comparison")
                dialog.locator(":scope > details > summary").click()
                dialog.locator("[data-artifact]").select_option("ART-RTL")
                dialog.locator("[data-module]").fill("sync_fifo")
                dialog.locator("[data-reverse] button").last.click()
                expect(dialog.locator("[data-reverse-status]")).to_contain_text("構文範囲のみ", timeout=30000)
                expect(dialog.locator("[data-reverse-list]")).to_contain_text("TR-RTL-003-A")
                dialog.locator("[data-reason]").fill("Retained draft")
                dialog.locator("[data-close]").click()
                prompt = page.get_by_role("dialog", name="未記録の判断")
                prompt.get_by_role("button", name="保持して閉じる").click()
                expect(dialog).not_to_be_visible()
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog.locator("[data-trace]").fill("TR-RTL-003-A")
                dialog.locator("[data-instance]").fill("top.u_fifo")
                dialog.locator("[data-open] button").click()
                expect(dialog.locator("[data-reason]")).to_have_value("Retained draft", timeout=15000)
                dialog.locator("[data-close]").click()
                prompt.get_by_role("button", name="破棄して閉じる").click()
                expect(dialog).not_to_be_visible()
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()

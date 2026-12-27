"""Opt-in browser check for coverage detail to original source navigation."""
import os
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
import shutil
import tempfile
import unittest

import benchmark_million_candidates as bench
from document_structure import decompose
from spec_inventory import inspect
from atomic_workbench import prepare as prepare_atomic
from origin_workbench import submit as submit_origin, review_bound as review_origin
from planner_workbench import make_plan, persist
from extraction_perspectives import common_library
from ip_perspective_packs import load_packs
from extraction_perspectives import library_digest
from perspective_workbench import pending_requeues
from run_workbench import package as run_package
import run_workbench as runs
from pass_workbench import make_policy
from requirement_atom_store import Store as AtomicStore
from source_coverage_build import build, identity_map
from source_coverage_store import SourceCoverageStore
from source_identity import SourceLedger, manifest_digest
from source_identity_import import structure_elements


@unittest.skipUnless(os.environ.get("SAEL_BROWSER_TEST") == "1", "opt-in browser test")
class CoverageBrowserTest(unittest.TestCase):
    def test_pending_to_original(self):
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            shutil.copytree(bench.ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))
            if os.environ.get("SAEL_REFERENCE_SCREENSHOT_DIR"):
                with (project / "specs/fifo.md").open("a", encoding="utf-8") as source:
                    source.write("\n\n第 3 章を参照。\n")
            server, model = bench.build(project, tmp)
            try:
                doc = inspect(project, "specs/fifo.md")
                manifest = decompose(project / doc["relativePath"], document_id=doc["documentId"],
                                     revision_id=doc["revisionId"], expected_hash=doc["sha256"])
                db = project / ".sael/coverage"
                db.mkdir(parents=True, exist_ok=True)
                ledger = SourceLedger(db / "identity.sqlite3")
                try:
                    elements = structure_elements(manifest)
                    revision = (doc["revisionId"], manifest_digest(elements))
                    ledger.commit(ledger.preview(doc["documentId"], revision, elements, doc["sha256"]),
                                  elements, doc["sha256"])
                    ids = identity_map(ledger.db, doc, manifest)
                    scope = build(dict(documents=[doc]), {doc["documentId"]: manifest}, {doc["documentId"]: ids},
                                  scope_id="COV-BROWSER", project=model.config["projectId"],
                                  snapshot=model.snapshot_id, profile=model.profile)
                finally:
                    ledger.close()
                store = SourceCoverageStore(db / "source.sqlite3")
                try:
                    store.save_scope(scope, "test", "fixture")
                    scope = store.load_scope(scope["coverageScopeId"])
                finally:
                    store.close()
                manifest = dict(coverageScopeId=scope["coverageScopeId"], snapshotId=model.snapshot_id,
                    profileId=model.profile, decompositionDigest=scope["decompositionDigest"],
                    scopes=[dict(scopeId="fifo", status="confirmed", confirmedBy="reviewer",
                                 ipKinds=["fifo"], profiles=["sync"],
                                 occurrences=[e["occurrenceId"] for e in scope["entries"][:-1]])])
                (db / "ip-scopes.json").write_text(json.dumps(manifest), encoding="utf8")
                identity = sqlite3.connect(db / "identity.sqlite3")
                try:
                    oid, text = identity.execute("SELECT occurrence_id,text FROM occurrences "
                        "WHERE kind='PARAGRAPH' AND length(text) BETWEEN 10 AND 300 LIMIT 1").fetchone()
                    spec = dict(groupId="GROUP-BROWSER", scope=dict(ip="FIFO"),
                        sources=[dict(occurrenceId=oid, locatorRef="L", text=text, start=0)],
                        children=[dict(draftId="ATOM-1", occurrenceId=oid, locatorRef="L", quote=text,
                                       trigger=dict(event="write"), effect=dict(kind="update", target="pointer", value=1))])
                    prepared, digest = prepare_atomic(spec, scope, identity)
                    atoms = AtomicStore(db / "atoms.sqlite3")
                    try:
                        run_id = atoms.record_run(prepared, model.snapshot_id, "pv", "v", digest, "fixture")
                    finally:
                        atoms.db.close()
                finally:
                    identity.close()
                revision_id = scope["documents"][0]["revisionId"]
                submit_origin(project, model.snapshot_id, model.profile, scope["coverageScopeId"], run_id,
                              dict(candidateId="ORIGIN-BROWSER", origin="EXPLICIT", statement=text,
                                   formula=dict(symbol="write"),
                                   scope=dict(ip="FIFO", profile=model.profile, revisionId=model.snapshot_id),
                                   sourceEvidence=[dict(occurrenceId=oid, locatorRef="L",
                                                        revisionId=revision_id, quote=text)]),
                              "candidate", "fixture", "source")
                review_origin(project, model.snapshot_id, model.profile, scope["coverageScopeId"],
                              "ORIGIN-BROWSER", "review", "APPROVED", "fixture", "checked",
                              dict(sourceEntails=True, scopeConfirmed=True))
                submit_origin(project, model.snapshot_id, model.profile, scope["coverageScopeId"], run_id,
                              dict(candidateId="DERIVED-BROWSER", origin="DERIVED", statement="write",
                                   scope=dict(ip="FIFO", profile=model.profile, revisionId=model.snapshot_id),
                                   sourceEvidence=[dict(occurrenceId=oid, locatorRef="L",
                                                        revisionId=revision_id, quote=text)],
                                   premises=["ORIGIN-BROWSER"], formula=dict(symbol="write"),
                                   derivation=dict(expression="write")),
                              "candidate", "fixture", "derive")
                with closing(sqlite3.connect(db / "identity.sqlite3")) as identity:
                    rows = identity.execute("SELECT occurrence_id,content_hash,text,locator FROM occurrences").fetchall()
                metadata = {oid: dict(occurrenceId=oid, order=i, groupId=oid, digest=digest,
                                      tokens=max(1, len(body or "") // 3), status="available" if body else "unavailable",
                                      version=scope["documents"][0]["revisionId"],
                                      documentId=scope["documents"][0]["sourceId"], locator=json.loads(locator))
                            for i, (oid, digest, body, locator) in enumerate(rows)}
                first = next(e["occurrenceId"] for e in scope["entries"] if e["processingRole"] == "PRIMARY")
                context_id = next(oid for oid in metadata if oid != first and metadata[oid]["status"] == "available")
                metadata[first]["requires"] = [dict(occurrenceId=context_id, reason="TERMS", required=True)]
                self.assertEqual(server.state.signature(model), server.state.stamp,
                                 "derived workbench files must not invalidate the project snapshot")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page(viewport={"width": 1600, "height": 1000})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        try:
                            page.locator("#source-coverage-open").wait_for(state="attached", timeout=10000)
                        except Exception as exc:
                            raise AssertionError(f"Workbench startup failed: {errors}") from exc
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#source-coverage-open").click()
                        coverage = page.get_by_role("dialog", name="原文カバレッジ")
                        coverage.get_by_text("処理 0/", exact=False).wait_for()
                        coverage.get_by_role("button", name="原文マップへ").first.click()
                        source = page.get_by_role("dialog", name="原文 Coverage Map")
                        source.locator("[data-original] div").first.wait_for()
                        self.assertTrue(source.locator("[data-original]").inner_text())
                        if os.environ.get("SAEL_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "coverage-original-dark.jpg"), type="jpeg", quality=80)
                            source.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#source-coverage-open").click()
                            coverage.get_by_role("button", name="原文マップへ").first.click()
                            source.locator("[data-original] div").first.wait_for()
                            page.screenshot(path=str(out / "coverage-original-light.jpg"), type="jpeg", quality=80)
                        source.locator("[data-close]").click()
                        page.locator("#source-perspective-open").wait_for(state="attached")
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#source-perspective-open").click()
                        perspective = page.get_by_role("dialog", name="原文×抽出観点")
                        perspective.locator("[data-state]").select_option("UNPROCESSED")
                        perspective.locator("[data-status]").filter(has_text="状態該当").wait_for()
                        perspective.locator("[data-mode]").select_option("review")
                        perspective.locator("[data-state]").select_option("REVIEW_APPROVED")
                        perspective.locator("[data-status]").filter(has_text="状態該当 0").wait_for()
                        perspective.locator("[data-state]").select_option("")
                        perspective.locator("[data-mode]").select_option("processing")
                        perspective.locator("tbody button").first.click()
                        perspective.get_by_role("heading", name="質問", exact=True).wait_for()
                        self.assertTrue(perspective.locator("[data-detail] pre").nth(1).inner_text())
                        form = perspective.locator("[data-detail] form")
                        if os.environ.get("SAEL_REQUEUE_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_REQUEUE_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "requeue-dark.jpg"), type="jpeg", quality=80)
                            perspective.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#source-perspective-open").click()
                            perspective.locator("tbody button").first.click()
                            form = perspective.locator("[data-detail] form")
                            form.get_by_placeholder("確認者").wait_for()
                            page.screenshot(path=str(out / "requeue-light.jpg"), type="jpeg", quality=80)
                        form.get_by_placeholder("確認者").fill("reviewer")
                        form.get_by_placeholder("再投入理由").fill("Inspect source again")
                        form.get_by_role("button", name="再投入を登録").click()
                        status = form.locator("span").filter(has_text=re.compile(r".+"))
                        status.wait_for()
                        self.assertIn("再投入待ちを登録しました", status.inner_text())
                        if os.environ.get("SAEL_SCREENSHOT_DIR"):
                            page.screenshot(path=str(out / "perspective-light.jpg"), type="jpeg", quality=80)
                            perspective.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#source-perspective-open").click()
                            perspective.locator("tbody button").first.click()
                            perspective.get_by_role("heading", name="質問", exact=True).wait_for()
                            page.screenshot(path=str(out / "perspective-dark.jpg"), type="jpeg", quality=80)
                        perspective.get_by_role("button", name="原文マップへ").click()
                        source.locator("[data-original] div").first.wait_for()
                        source.locator("[data-close]").click()
                        page.locator("#ip-perspective-open").wait_for(state="attached")
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#ip-perspective-open").click()
                        ip = page.get_by_role("dialog", name="IP別抽出観点")
                        ip.locator("[data-pack] option[value='IP-FIFO']").wait_for(state="attached")
                        ip.locator("[data-issues]").click()
                        ip.locator("[data-unassigned] button").first.wait_for()
                        ip.locator("[data-issues]").click()
                        ip.locator("[data-pack]").select_option("IP-FIFO")
                        ip.locator("tbody tr").filter(has_text="IP-FIFO").first.click()
                        if os.environ.get("SAEL_IP_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_IP_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "ip-perspective-dark.jpg"), type="jpeg", quality=80)
                            ip.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ip-perspective-open").click()
                            ip.locator("[data-pack] option[value='IP-FIFO']").wait_for(state="attached")
                            ip.locator("[data-pack]").select_option("IP-FIFO")
                            ip.locator("tbody tr").filter(has_text="IP-FIFO").first.click()
                            page.screenshot(path=str(out / "ip-perspective-light.jpg"), type="jpeg", quality=80)
                        ip.get_by_role("button", name="原文マップへ").click()
                        source.locator("[data-original] div").first.wait_for()
                        source.locator("[data-close]").click()
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#atomic-review-open").click()
                        atomic = page.get_by_role("dialog", name="原子要求レビュー")
                        atomic.locator("[data-source] mark").first.wait_for()
                        atomic.locator("[data-links] path").first.wait_for(state="attached")
                        if os.environ.get("SAEL_ATOMIC_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_ATOMIC_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "atomic-dark.jpg"), type="jpeg", quality=80)
                            atomic.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#atomic-review-open").click()
                            atomic.locator("[data-links] path").first.wait_for(state="attached")
                            page.screenshot(path=str(out / "atomic-light.jpg"), type="jpeg", quality=80)
                        atomic.locator("[data-close]").click()
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.get_by_text("要求出自", exact=True).click()
                        origin = page.get_by_role("dialog", name="要求出自レビュー")
                        origin.locator("tbody tr").filter(has_text="ORIGIN-BROWSER").click()
                        origin.locator("[data-source] mark").first.wait_for()
                        origin.locator("[data-links] path").first.wait_for(state="attached")
                        self.assertIn("EXPLICIT", origin.locator("[data-states]").inner_text())
                        origin.locator("tbody tr").filter(has_text="DERIVED-BROWSER").click()
                        origin.locator("[data-refs] button").filter(has_text="ORIGIN-BROWSER").click()
                        origin.locator("[data-states]").filter(has_text="EXPLICIT").wait_for()
                        if os.environ.get("SAEL_ORIGIN_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_ORIGIN_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "origin-light.jpg"), type="jpeg", quality=80)
                            origin.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.get_by_text("要求出自", exact=True).click()
                            origin.locator("tbody tr").filter(has_text="ORIGIN-BROWSER").click()
                            origin.locator("[data-links] path").first.wait_for(state="attached")
                            page.screenshot(path=str(out / "origin-dark.jpg"), type="jpeg", quality=80)
                        origin.locator("[data-close]").click()
                        library = common_library()
                        with closing(sqlite3.connect(db / "perspectives.sqlite3")) as perspectives:
                            queued = pending_requeues(perspectives, scope, library_digest(library))
                        meta, shards = make_plan(scope, metadata, None, load_packs(), library, requeue_keys=queued)
                        persist(db / "plans.sqlite3", meta, shards)
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#ai-planner-open").click()
                        planner = page.get_by_role("dialog", name="AIタスク計画")
                        planner.locator("tbody tr").first.click()
                        planner.locator("[data-primary] button").first.wait_for()
                        self.assertIn("PRIMARY", planner.locator("[data-source-preview]").inner_text())
                        if planner.locator("[data-context] button").count():
                            planner.locator("[data-context] button").first.click()
                            self.assertIn("SUPPLEMENTARY", planner.locator("[data-source-preview]").inner_text())
                        if os.environ.get("SAEL_PLANNER_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_PLANNER_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "planner-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").first.click()
                            planner.locator("[data-primary] button").first.wait_for()
                            page.screenshot(path=str(out / "planner-light.jpg"), type="jpeg", quality=80)
                        planner.get_by_text("予算・品質上限の再計画プレビュー", exact=True).click()
                        planner.locator("[data-budget-preview]").click()
                        planner.locator("[data-budget-summary] table").wait_for()
                        self.assertIn("NOT_RUN", planner.locator("[data-budget-summary]").inner_text())
                        if os.environ.get("SAEL_BUDGET_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_BUDGET_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "budget-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").first.click()
                            if not planner.locator("[data-budget-preview]").is_visible():
                                planner.get_by_text("予算・品質上限の再計画プレビュー", exact=True).click()
                            planner.locator("[data-budget-preview]").click()
                            planner.locator("[data-budget-summary] table").wait_for()
                            page.screenshot(path=str(out / "budget-light.jpg"), type="jpeg", quality=80)
                        planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                        planner.get_by_text("永続実行台帳・再開", exact=True).click()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="台帳未作成").wait_for()
                        planner.locator("[data-run-actor]").fill("fixture")
                        planner.locator("[data-run-reason]").fill("initialize test")
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="状態を再取得").wait_for()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="残存").wait_for()
                        if os.environ.get("SAEL_RUN_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_RUN_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "run-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="残存").wait_for()
                            page.screenshot(path=str(out / "run-light.jpg"), type="jpeg", quality=80)
                        planner.locator("[data-run-op]").select_option("claim")
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="状態を再取得").wait_for()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                        run_state = json.loads(planner.locator("[data-run-state]").text_content())
                        planner.locator("[data-run-op]").select_option("preview-output")
                        planner.locator("[data-run-payload]").fill(json.dumps(dict(
                            attempt=run_state["attempt"], generation=run_state["generation"],
                            raw='{"broken":', finish=dict(finishReason="length"), usage=None)))
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="TRUNCATED").wait_for()
                        self.assertIn("構造完了 false", planner.locator("[data-run-summary]").inner_text())
                        if os.environ.get("SAEL_OUTPUT_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_OUTPUT_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "output-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                            planner.locator("[data-run-op]").select_option("preview-output")
                            page.once("dialog", lambda dialog: dialog.accept())
                            planner.locator("[data-run-apply]").click()
                            planner.locator("[data-run-summary]").filter(has_text="TRUNCATED").wait_for()
                            page.screenshot(path=str(out / "output-light.jpg"), type="jpeg", quality=80)
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                        planner.locator("[data-run-op]").select_option("preview-contract")
                        planner.locator("[data-run-package]").click()
                        expect(planner.locator("[data-run-payload]")).to_have_value(re.compile("contractVersion"))
                        payload = json.loads(planner.locator("[data-run-payload]").input_value())
                        payload["raw"] += json.dumps(dict(type="trailer", returnedCount=0)) + "\n"
                        planner.locator("[data-run-payload]").fill(json.dumps(payload))
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="ヘッダ 有効").wait_for()
                        if os.environ.get("SAEL_CONTRACT_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_CONTRACT_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "contract-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                            planner.locator("[data-run-op]").select_option("preview-contract")
                            page.once("dialog", lambda dialog: dialog.accept())
                            planner.locator("[data-run-apply]").click()
                            planner.locator("[data-run-summary]").filter(has_text="ヘッダ 有効").wait_for()
                            page.screenshot(path=str(out / "contract-light.jpg"), type="jpeg", quality=80)
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                        header = json.loads(payload["raw"].splitlines()[0])
                        package = run_package(project, model.snapshot_id, model.profile, header["taskId"])
                        entry = package["primary"][0]
                        source = entry["source"]
                        record = dict(type="obligation", **{k: v for k, v in header.items() if k != "type"},
                            obligationId=entry["obligationId"], occurrenceId=entry["occurrenceId"],
                            perspectiveId=entry["perspectiveId"], perspectiveRevision=entry["perspectiveRevision"],
                            disposition="EXTRACTED", requirements=[dict(localDraftId="D1", origin="EXPLICIT",
                            statement=source["text"], unformalized=dict(text=source["text"], reason="fixture"),
                            evidence=[dict(occurrenceId=entry["occurrenceId"], locatorRef=source["locatorRef"],
                                           quote=source["text"])], unresolvedFields=[])],
                            findings=[], unprocessedRanges=[])
                        negative_entry = package["primary"][1]
                        negative_source = negative_entry["source"]
                        negative = dict(type="obligation", **{k: v for k, v in header.items() if k != "type"},
                            obligationId=negative_entry["obligationId"], occurrenceId=negative_entry["occurrenceId"],
                            perspectiveId=negative_entry["perspectiveId"],
                            perspectiveRevision=negative_entry["perspectiveRevision"], disposition="NO_REQUIREMENT",
                            requirements=[], findings=[], unprocessedRanges=[], reason="Local fixture review",
                            scopeChecked=[negative_source["locatorRef"]])
                        payload["raw"] = "\n".join(map(json.dumps, [header, record, negative,
                            dict(type="trailer", returnedCount=2)])) + "\n"
                        planner.locator("[data-run-op]").select_option("submit-contract")
                        planner.locator("[data-run-payload]").fill(json.dumps(payload))
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="状態を再取得").wait_for()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="残存").wait_for()
                        planner.get_by_text("原文・要求の根拠台帳", exact=True).click()
                        planner.locator("[data-ev-preview]").first.click()
                        try:
                            planner.locator("[data-ev-links] tr").first.wait_for(timeout=5000)
                        except Exception as exc:
                            raise AssertionError(planner.locator("[data-ev-result]").text_content()[:1200]) from exc
                        planner.locator("[data-ev-links] tr").first.click()
                        self.assertTrue(planner.locator("[data-ev-quote]").first.inner_text())
                        occurrence = planner.locator("[data-ev-links] tr").first.locator("td").nth(1).inner_text()
                        planner.get_by_text("原文側の対応", exact=True).click()
                        planner.locator("[data-ev-source] button").filter(has_text=occurrence).first.click()
                        self.assertTrue(planner.locator("[data-ev-links] tr[aria-selected=true]").count())
                        if os.environ.get("SAEL_EVIDENCE_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_EVIDENCE_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "evidence-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-ev-preview]").is_visible():
                                planner.get_by_text("原文・要求の根拠台帳", exact=True).click()
                            planner.locator("[data-ev-preview]").click()
                            planner.locator("[data-ev-links] tr").first.wait_for()
                            planner.locator("[data-ev-links] tr").first.click()
                            page.screenshot(path=str(out / "evidence-light.jpg"), type="jpeg", quality=80)
                        planner.get_by_text("要求なし・対象外の独立レビュー", exact=True).click()
                        planner.locator("[data-neg-list]").click()
                        planner.locator("[data-neg-rows] tr").first.wait_for()
                        planner.locator("[data-neg-rows] tr").first.click()
                        planner.locator("[data-neg-packet]").click()
                        planner.locator("[data-neg-packet-view] p").first.wait_for()
                        command = json.loads(planner.locator("[data-neg-command]").input_value())
                        command["negativeDecision"]["reason"] = "Local source inspected"
                        planner.locator("[data-neg-command]").fill(json.dumps(command))
                        planner.locator("[data-neg-preview]").click()
                        expect(planner.locator("[data-neg-save]")).to_be_enabled()
                        if os.environ.get("SAEL_NEGATIVE_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_NEGATIVE_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "negative-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-neg-list]").is_visible():
                                planner.get_by_text("要求なし・対象外の独立レビュー", exact=True).click()
                            planner.locator("[data-neg-list]").click()
                            planner.locator("[data-neg-rows] tr").first.click()
                            planner.locator("[data-neg-packet]").click()
                            planner.locator("[data-neg-packet-view] p").first.wait_for()
                            planner.locator("[data-neg-command]").fill(json.dumps(command))
                            planner.locator("[data-neg-preview]").click()
                            expect(planner.locator("[data-neg-save]")).to_be_enabled()
                            page.screenshot(path=str(out / "negative-light.jpg"), type="jpeg", quality=80)
                        planner.locator("[data-close]").click()
                        policy = make_policy(meta, ["fixture-model-A", "fixture-model-B"], 2)["passes"]
                        pass_meta, pass_shards = make_plan(scope, metadata, None, load_packs(), library,
                                                           requeue_keys=queued, passes=policy)
                        persist(db / "plans-pass.sqlite3", pass_meta, pass_shards)
                        (db / "active-plan.json").write_text(json.dumps(dict(name="plans-pass.sqlite3")), encoding="utf8")
                        page.get_by_text("仕様漏れ探索", exact=True).click()
                        page.locator("#ai-planner-open").click()
                        planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                        if not planner.locator("[data-run-load]").is_visible():
                            planner.get_by_text("永続実行台帳・再開", exact=True).click()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="台帳未作成").wait_for()
                        planner.locator("[data-run-op]").select_option("initialize")
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="状態を再取得").wait_for()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="READY").wait_for()
                        planner.locator("[data-run-op]").select_option("claim")
                        page.once("dialog", lambda dialog: dialog.accept())
                        planner.locator("[data-run-apply]").click()
                        planner.locator("[data-run-summary]").filter(has_text="状態を再取得").wait_for()
                        planner.locator("[data-run-load]").click()
                        planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                        planner.get_by_text("分析 Pass と独立入力", exact=True).click()
                        planner.locator("[data-pass-overview]").click()
                        planner.locator("[data-pass-summary]").filter(has_text="UNKNOWN").wait_for()
                        planner.locator("[data-pass-package]").click()
                        planner.locator("[data-pass-summary]").filter(has_text="UNVERIFIED").wait_for()
                        expect(planner.locator("[data-pass-prepare]")).to_be_enabled()
                        planner.locator("[data-pass-session]").fill("fixture-session-A")
                        planner.locator("[data-pass-prepare]").click()
                        expect(planner.locator("[data-pass-result]")).to_contain_text("preparedBy")
                        planner.locator("[data-pass-matrix]").click()
                        planner.locator("[data-pass-rows] tr").first.wait_for()
                        if os.environ.get("SAEL_PASS_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_PASS_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "pass-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="RUNNING").wait_for()
                            if not planner.locator("[data-pass-overview]").is_visible():
                                planner.get_by_text("分析 Pass と独立入力", exact=True).click()
                            planner.locator("[data-pass-overview]").click()
                            planner.locator("[data-pass-summary]").filter(has_text="UNKNOWN").wait_for()
                            planner.locator("[data-pass-matrix]").click()
                            planner.locator("[data-pass-rows] tr").first.wait_for()
                            page.screenshot(path=str(out / "pass-light.jpg"), type="jpeg", quality=80)
                        task_a = planner.locator("[data-run-state]").text_content()
                        task_a = json.loads(task_a)["attempts"][0]["task_id"]
                        digest, shard = runs.load(project, model.snapshot_id, model.profile, task_a)
                        task_info = next(t for t in shard["plan"]["tasks"] if t["taskId"] == task_a)
                        first_key = runs.key(task_info["primary"][0])
                        task_b = next(t["taskId"] for t in shard["plan"]["tasks"]
                            if t["passId"] != task_info["passId"] and t["status"] == "PLANNED"
                            and any(runs.key(e) == first_key for e in t["primary"]))
                        def perform(task, op, payload=None):
                            return runs.action(project, model.snapshot_id, model.profile, task, op,
                                               "fixture", "comparison fixture", digest, payload)
                        perform(task_b, "claim")
                        from pass_workbench import blind_package
                        pack_b = blind_package(project, model.snapshot_id, model.profile, task_b, shard)
                        perform(task_b, "pass-prepare", dict(packageDigest=pack_b["package"]["digest"],
                                                            sessionRef="fixture-session-B"))
                        for tid, reverse in [(task_a, False), (task_b, True)]:
                            pack = run_package(project, model.snapshot_id, model.profile, tid)
                            e = next(e for e in pack["primary"] if e["obligationId"] == first_key)
                            src, header = e["source"], pack["contractHeader"]
                            guard = dict(op="symbol", name="reset")
                            if reverse:
                                guard = dict(op="not", args=[guard])
                            draft = dict(localDraftId="D", origin="EXPLICIT", statement="accept",
                                condition=guard, effect=dict(op="eq", args=[dict(op="symbol", name="accept"),
                                    dict(op="literal", value=1)]),
                                evidence=[dict(occurrenceId=e["occurrenceId"], locatorRef=src["locatorRef"],
                                               quote=src["text"])], unresolvedFields=[])
                            record = dict(type="obligation", **{k:v for k,v in header.items() if k != "type"},
                                obligationId=first_key, occurrenceId=e["occurrenceId"], perspectiveId=e["perspectiveId"],
                                perspectiveRevision=e["perspectiveRevision"], disposition="EXTRACTED",
                                requirements=[draft], findings=[], unprocessedRanges=[])
                            raw = "\n".join(map(json.dumps, [header, record, dict(type="trailer", returnedCount=1)])) + "\n"
                            perform(tid, "submit-contract", dict(attempt=pack["attempt"], generation=pack["generation"], raw=raw))
                        planner.get_by_text("Pass 間の意味的差分", exact=True).click()
                        planner.locator("[data-cmp-a]").fill(task_info["passId"])
                        planner.locator("[data-cmp-b]").fill(next(p["passId"] for p in policy if p["passId"] != task_info["passId"]))
                        planner.locator("[data-cmp-model]").fill(json.dumps(dict(kind="BOOLEAN_2STATE",
                            signals=["reset", "accept"], approvedBy="fixture", assumptions=[])))
                        planner.locator("[data-cmp-preview]").click()
                        planner.locator("[data-cmp-rows] tr").first.wait_for()
                        planner.locator("[data-cmp-rows] tr").first.click()
                        self.assertTrue(planner.locator("[data-cmp-formal]").inner_text())
                        self.assertTrue(planner.locator("[data-cmp-fields] tr[aria-label]").count())
                        if os.environ.get("SAEL_COMPARE_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_COMPARE_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / "compare-dark.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-cmp-preview]").is_visible():
                                planner.get_by_text("Pass 間の意味的差分", exact=True).click()
                            planner.locator("[data-cmp-preview]").click()
                            planner.locator("[data-cmp-rows] tr").first.wait_for()
                            planner.locator("[data-cmp-rows] tr").first.click()
                            page.screenshot(path=str(out / "compare-light.jpg"), type="jpeg", quality=80)
                        planner.get_by_text("抽出漏れレビュー", exact=True).click()
                        planner.locator("[data-gap-run]").click()
                        planner.locator("[data-gap-op]").filter(has=page.locator('option[value="gap-page"]:checked')).wait_for()
                        planner.locator("[data-gap-run]").click()
                        planner.locator("[data-gap-rows] tr").first.wait_for()
                        planner.locator("[data-gap-rows] tr").first.click()
                        planner.locator("[data-gap-run]").click()
                        planner.locator("[data-gap-source]").filter(has_text="locatorRef").wait_for()
                        self.assertNotIn('"requirements": [\n', planner.locator("[data-gap-compare]").inner_text())
                        if os.environ.get("SAEL_GAP_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_GAP_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            gap_id = json.loads(planner.locator("[data-gap-payload]").input_value())["planId"]
                            page.screenshot(path=str(out / "gap-light.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-gap-op]").is_visible():
                                planner.get_by_text("抽出漏れレビュー", exact=True).click()
                            planner.locator("[data-gap-op]").select_option("gap-page")
                            planner.locator("[data-gap-payload]").fill(json.dumps(dict(planId=gap_id, offset=0, limit=50)))
                            planner.locator("[data-gap-run]").click()
                            planner.locator("[data-gap-rows] tr").first.wait_for()
                            planner.locator("[data-gap-rows] tr").first.click()
                            planner.locator("[data-gap-run]").click()
                            planner.locator("[data-gap-source]").filter(has_text="locatorRef").wait_for()
                            page.screenshot(path=str(out / "gap-dark.jpg"), type="jpeg", quality=80)
                        if os.environ.get("SAEL_REFERENCE_SCREENSHOT_DIR"):
                            out = Path(os.environ["SAEL_REFERENCE_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            planner.get_by_text("章間参照の棚卸し", exact=True).click()
                            planner.locator("[data-ref-preview]").click()
                            planner.locator("[data-ref-rows] tr").first.wait_for()
                            planner.locator("[data-ref-rows] tr").first.click()
                            planner.locator("[data-ref-source]").filter(has_text="第 3 章").wait_for()
                            self.assertTrue(planner.locator("[data-ref-target]").inner_text())
                            page.screenshot(path=str(out / "references-first.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-ref-preview]").is_visible():
                                planner.get_by_text("章間参照の棚卸し", exact=True).click()
                            planner.locator("[data-ref-preview]").click()
                            planner.locator("[data-ref-rows] tr").first.wait_for()
                            planner.locator("[data-ref-rows] tr").first.click()
                            planner.locator("[data-ref-source]").filter(has_text="第 3 章").wait_for()
                            page.screenshot(path=str(out / "references-second.jpg"), type="jpeg", quality=80)
                        if os.environ.get("SAEL_GRAPH_SCREENSHOT_DIR"):
                            import semantic_graph_workbench as graph_workbench
                            from semantic_graph import UNKNOWN_FIELDS
                            identity = sqlite3.connect(db / "identity.sqlite3")
                            source_oid, source_text = identity.execute(
                                "SELECT occurrence_id,text FROM occurrences WHERE kind='PARAGRAPH' "
                                "AND length(text) BETWEEN 10 AND 300 LIMIT 1").fetchone()
                            identity.close()
                            unknown = {k: "fixture unspecified" for k in UNKNOWN_FIELDS}
                            nodes = [dict(id=i, name=i, kind=k, scopeId=scope["coverageScopeId"],
                                          unknownReasons=unknown) for i,k in
                                     [("write","Event"),("read","Event"),("occupancy","Resource")]]
                            edges = [dict(edgeId=i, fromNodeId=i, toNodeId="occupancy", kind="UPDATES",
                                origin="EXPLICIT", evidenceRefs=["E"], sourceOccurrenceRefs=[source_oid])
                                for i in ("write","read")]
                            spec = dict(nodes=nodes, edges=edges, evidence=[dict(id="E", occurrenceId=source_oid,
                                        start=0, quote=source_text)])
                            graph_call = lambda op, payload: graph_workbench.action(
                                project, scope, op, "fixture", "source checked", payload)
                            token = graph_call("graph-preview", spec)["previewDigest"]
                            graph_call("graph-save", dict(graph=spec, previewDigest=token))
                            out = Path(os.environ["SAEL_GRAPH_SCREENSHOT_DIR"])
                            out.mkdir(parents=True, exist_ok=True)
                            planner.get_by_text("意味グラフ・資源探索", exact=True).click()
                            planner.locator("[data-explore-max-findings]").fill("1")
                            planner.locator("[data-graph-explore]").click()
                            planner.locator("[data-explore-status]").filter(has_text="未探索").wait_for()
                            self.assertTrue(planner.locator("[data-graph-resume]").is_enabled())
                            page.screenshot(path=str(out / "graph-first.jpg"), type="jpeg", quality=80)
                            planner.locator("[data-graph-resume]").click()
                            planner.locator("[data-explore-status]").filter(has_text="探索区間終了").wait_for()
                            planner.locator("[data-close]").click()
                            page.get_by_text("表示", exact=True).click()
                            page.locator("#theme").click()
                            page.get_by_text("仕様漏れ探索", exact=True).click()
                            page.locator("#ai-planner-open").click()
                            planner.locator("tbody tr").filter(has_text="PLANNED").first.click()
                            if not planner.locator("[data-run-load]").is_visible():
                                planner.get_by_text("永続実行台帳・再開", exact=True).click()
                            planner.locator("[data-run-load]").click()
                            planner.locator("[data-run-summary]").filter(has_text="PARTIAL").wait_for()
                            if not planner.locator("[data-graph-explore]").is_visible():
                                planner.get_by_text("意味グラフ・資源探索", exact=True).click()
                            planner.locator("[data-explore-max-findings]").fill("1")
                            planner.locator("[data-graph-explore]").click()
                            planner.locator("[data-explore-status]").filter(has_text="未探索").wait_for()
                            page.screenshot(path=str(out / "graph-second.jpg"), type="jpeg", quality=80)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()

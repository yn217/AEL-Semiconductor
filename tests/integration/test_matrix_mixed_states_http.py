"""#64 / PRD-013 (AT-011/014/026): one real project holds every state at once - PASS, FAIL, not run, approved N/A, undecided
applicability, unlinked - and the Workbench matrix/coverage HTTP routes must filter, search and count them consistently.
The evidence run goes through the real manifest import; the expectations come from how the fixture was built, not from the
matrix output."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import model_loader
import reviews
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server

PASS_OB, FAIL_OB, NOTRUN_OB = "OB-003-01-01", "OB-003-01-02", "OB-003-01-03"      # CP-01/02/03 of VP-FIFO-003-01
NA_OB, UNDECIDED_OB = "OB-003-02-01", "OB-003-02-02"
APPROVED_REQ, APPROVED_PATTERN, APPROVED_OB = "REQ-FIFO-001", "VP-FIFO-001-01", "OB-001-01-01"   # fully approved chain, PASS
UNLINKED_OB = "OB-001-01-02"                                                                    # REQ-FIFO-008, nothing approved
UNRESOLVED_REQ = "REQ-FIFO-003-C"                                                               # its linked range no longer resolves
APPROVED_TARGETS = (APPROVED_REQ, APPROVED_PATTERN, "TR-RTL-001", "TR-VP-001-01-001")


def build(directory, broken_range=False):
    project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "mixed")
    sidecar = project / ".sael"
    for name, applicability, review in ((NA_OB, "NA", "REV-MIX-NA"), (UNDECIDED_OB, "undecided", None)):
        path = sidecar / "obligations" / f"{name}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["applicability"] = applicability
        if review:
            record["reviewId"] = review
        path.write_text(json.dumps(record), encoding="utf-8")
    base = model_loader.load(project)
    approval = dict(schemaVersion=1, kind="Review", id="REV-MIX-NA", revision=1, title="Test fixture only", reviewer="fixture",
                    owner="fixture", lifecycle="reviewed", targetId=NA_OB, targetDigest=base.target_digest(NA_OB),
                    profileDigest=model_loader.digest(base.profiles[base.profile]), previousReviewId=None, decision="approved",
                    reason="synthetic applicability approval for the mixed-state test", reviewedAt="2026-01-01T00:00:00Z")
    (sidecar / "reviews").mkdir(exist_ok=True)
    (sidecar / "reviews" / "REV-MIX-NA.json").write_text(json.dumps(approval), encoding="utf-8")
    for key in APPROVED_TARGETS:
        model = model_loader.load(project)
        state = reviews.describe(model, model.records[key])
        reviews.write(project, model, "/api/v1/reviews", dict(
            profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=key,
            targetDigest=state["targetDigest"], decision="approved", reason="fixture"))
    if broken_range:
        # A source range that no longer resolves raises a blocking ANC-001, which by design blocks every run, so no run is imported.
        model = model_loader.load(project)
        link, = [t for t in model.by_kind["Trace"] if t["from"]["id"] == UNRESOLVED_REQ and t["relation"] == "implemented_by"]
        anchor_path, = (sidecar / "anchors").rglob(link["anchors"][0]["anchorId"] + ".json")
        anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
        anchor["locator"]["textHash"] = "0" * 64
        anchor_path.write_text(json.dumps(anchor), encoding="utf-8")
        return project
    log = b"CP-01 pass, CP-02 fail, CP-03 not run: test fixture only\n"
    (project / "verif" / "mixed.log").write_bytes(log)
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-MIX-LOG", title="Mixed fixture log", revision=1, lifecycle="draft",
                    owner="fixture", artifactKind="log", path="verif/mixed.log", contentHash=hashlib.sha256(log).hexdigest(),
                    profiles=["default"])
    (sidecar / "artifacts" / "ART-MIX-LOG.json").write_text(json.dumps(artifact), encoding="utf-8")
    model = model_loader.load(project)
    results = [dict(patternId="VP-FIFO-003-01", checkpointId=cp, artifactId="ART-MIX-LOG", reason="mixed fixture", status=status)
               for cp, status in (("CP-01", "pass"), ("CP-02", "fail"), ("CP-03", "not_run"))]
    results += [dict(patternId=APPROVED_PATTERN, checkpointId=cp, artifactId="ART-MIX-LOG", reason="mixed fixture", status="pass")
                for cp in ("CP-01", "CP-02")]
    run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-MIX", revision=1, runId="run-mixed", title="Mixed", owner="fixture",
               lifecycle="draft", profileId="default", tool=dict(name="fixture", version="1.0"), seed=1,
               startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-MIX-LOG"],
               results=results, inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))
    manifest = Path(directory) / "manifest.json"
    manifest.write_text(json.dumps(run), encoding="utf-8")
    evidence.import_manifest(model, manifest, False)
    # A second, later run reports CP-01 as not run: one not-run result beside a PASS must not hide the PASS or flag "未実施".
    second = dict(run, id="EV-MIX2", runId="run-mixed-2", results=[dict(results[0], status="not_run")])
    manifest.write_text(json.dumps(second), encoding="utf-8")
    evidence.import_manifest(model_loader.load(project), manifest, False)
    historical_pass = [dict(results[2], status="pass")]
    old = dict(run, id="EV-OLD", runId="run-old", results=historical_pass,
               inputs=dict(run["inputs"], rtlDigest="f" * 64))
    demo = dict(run, id="EV-DEMO", runId="run-demo", results=historical_pass, provenance="synthetic")
    for historical in (old, demo):
        manifest.write_text(json.dumps(historical), encoding="utf-8")
        evidence.import_manifest(model_loader.load(project), manifest, False)
    return project


class MixedStates(unittest.TestCase):
    def test_every_state_at_once_filters_search_and_counts_agree(self):
        with tempfile.TemporaryDirectory() as directory:
            model = model_loader.load(build(directory))
            self.assertFalse(model.fatal)
            self.assertEqual(model.runs["EV-MIX"], "current")
            self.assertEqual(model.runs["EV-OLD"], "stale")
            self.assertEqual(model.runs["EV-DEMO"], "demo")
            with matrix_server(model) as get:
                everything = get("matrix")
                total = everything["total"]
                rows = {r["ob"]["id"]: r for r in everything["items"] if r["ob"]}
                for key in (PASS_OB, FAIL_OB, NOTRUN_OB, NA_OB, UNDECIDED_OB):
                    self.assertIn(key, rows)
                for flag in ("FAIL 記録", "未実施", "対象外・承認済み", "適用未決"):
                    page = get("matrix", flag=flag)
                    self.assertEqual(page["total"], len(page["items"]))
                    for row in page["items"]:
                        self.assertIn(flag, row["flags"], flag)
                    self.assertLessEqual(page["total"], total)
                ids = lambda flag, **q: {r["ob"]["id"] for r in get("matrix", flag=flag, **q)["items"] if r["ob"]}
                self.assertEqual(ids("FAIL 記録"), {FAIL_OB})                                # only the failed checkpoint
                self.assertIn(NOTRUN_OB, ids("未実施"))
                self.assertNotIn(PASS_OB, ids("未実施"))
                self.assertNotIn(FAIL_OB, ids("未実施"))
                self.assertNotIn(PASS_OB, ids("FAIL 記録"))
                self.assertEqual(ids("対象外・承認済み"), {NA_OB})
                self.assertIn(UNDECIDED_OB, ids("適用未決"))
                self.assertNotIn(NA_OB, ids("適用未決"))                                      # approved N/A is decided, not pending
                self.assertNotIn(PASS_OB, ids("適用未決"))
                self.assertEqual(ids("FAIL 記録", term=FAIL_OB.lower()), {FAIL_OB})            # search narrows a filter
                self.assertEqual(ids("FAIL 記録", term=PASS_OB.lower()), set())
                self.assertEqual(get("matrix", flag="FAIL 記録", term="no-such-text")["total"], 0)
                gap = ids("証跡不足")                                                          # evidence missing or not tied to an artifact
                self.assertNotIn(FAIL_OB, gap)                                                 # one current verdict with an artifact
                self.assertIn(PASS_OB, gap)                                                    # competing current runs need selection
                self.assertIn(NOTRUN_OB, gap)                                                  # not_run is not a verdict
                self.assertNotIn(NA_OB, gap)                                                    # approved N/A needs no evidence
                self.assertTrue(gap)                                                            # the untouched obligations have none
                for key in gap:
                    self.assertEqual(rows[key]["ob"]["applicability"], "applicable" if key != UNDECIDED_OB else "undecided")
                self.assertEqual(ids("証跡不足", term=NOTRUN_OB.lower()), {NOTRUN_OB})
                summary = get("matrix-coverage")["summary"]
                counts, rates = summary["counts"], summary["rates"]
                self.assertEqual((counts["na"], counts["undecided"]), (1, 1))                  # exactly what the fixture set
                self.assertEqual(counts["applicable"] + counts["na"] + counts["undecided"], rates["applicability"]["denominator"])
                self.assertEqual(rates["applicability"]["denominator"], total)
                # The run reported PASS / FAIL / not_run, but nothing here is linked or approved, so none of it counts as covered:
                # unknown and unapproved evidence is never promoted to PASS.
                self.assertEqual(sorted(rows[PASS_OB]["observations"]), ["current NOT_RUN", "current PASS"])   # both runs stay visible
                self.assertEqual(rows[FAIL_OB]["observations"], ["current FAIL"])
                self.assertCountEqual(rows[NOTRUN_OB]["observations"], ["current NOT_RUN", "stale PASS", "DEMO PASS"])
                self.assertIn("パターン候補のみ", rows[PASS_OB]["flags"])
                # Only the fully approved chain with a current PASS counts; the unapproved PASS/FAIL/not-run rows stay out.
                self.assertEqual((counts["evaluated"], counts["passed"]), (1, 1))
                self.assertEqual(rows[APPROVED_OB]["observations"], ["current PASS"])
                self.assertNotIn("パターン未リンク", rows[APPROVED_OB]["flags"])
                self.assertNotIn("RTL 不足", rows[APPROVED_OB]["flags"])
                self.assertNotIn("範囲未解決", rows[APPROVED_OB]["flags"])
                self.assertNotIn("証跡不足", rows[APPROVED_OB]["flags"])
                for flag in ("FAIL 記録", "未実施", "適用未決", "対象外・承認済み"):
                    self.assertNotIn(APPROVED_OB, ids(flag), flag)
                unlinked = ids("パターン未リンク") | ids("パターン候補のみ")
                self.assertEqual(get("matrix", flag="パターン未リンク")["total"], len(get("matrix", flag="パターン未リンク")["items"]))
                for key in (PASS_OB, FAIL_OB, NOTRUN_OB, UNDECIDED_OB, UNLINKED_OB):
                    self.assertIn(key, unlinked)                                                # recorded results do not link a pattern
                self.assertNotIn(APPROVED_OB, unlinked)
                self.assertNotIn(NA_OB, unlinked)                                               # approved N/A is out of scope
                for key in unlinked:
                    self.assertTrue({"パターン未リンク", "パターン候補のみ"} & set(rows[key]["flags"]))
                self.assertEqual(ids("パターン未リンク", term=APPROVED_OB.lower()) |
                                 ids("パターン候補のみ", term=APPROVED_OB.lower()), set())
                self.assertEqual(ids("パターン候補のみ", term=FAIL_OB.lower()), {FAIL_OB})
                self.assertEqual(ids("範囲未解決"), set())                                      # every range resolves in this project
                self.assertIsNone(rates["passed"]["denominator"])                              # undecided makes the denominator unknown
                self.assertEqual(get("matrix-coverage")["summary"], summary)                   # reading is stable and side-effect free

    def test_unresolved_range_and_missing_rtl_coexist_with_approved_and_na_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            model = model_loader.load(build(directory, broken_range=True))
            with matrix_server(model) as get:
                rows = {r["ob"]["id"]: r for r in get("matrix")["items"] if r["ob"]}
                ids = lambda flag, **q: {r["ob"]["id"] for r in get("matrix", flag=flag, **q)["items"] if r["ob"]}
                unresolved, rtl = ids("範囲未解決"), ids("RTL 不足")
                self.assertTrue(unresolved)
                own = {k for k, r in rows.items() if r["req"]["id"] == UNRESOLVED_REQ}
                self.assertTrue(own and own <= unresolved)                                      # every row of the broken requirement
                self.assertLess(len(unresolved), len(rows))                                     # not every row is flagged
                for key in unresolved:
                    self.assertIn("範囲未解決", rows[key]["flags"])
                    self.assertFalse(rows[key]["counts"].get("rtl"))                            # no RTL credit for an unresolved range
                self.assertTrue(unresolved <= rtl)                                              # both gaps on the same rows
                self.assertTrue(rtl - unresolved)                                               # plain RTL gaps without a broken range
                self.assertNotIn(APPROVED_OB, rtl)                                              # approved, resolved implemented_by link
                self.assertNotIn(APPROVED_OB, unresolved)
                self.assertTrue(rows[APPROVED_OB]["counts"].get("rtl"))
                self.assertNotIn(NA_OB, rtl)                                                    # approved N/A is out of scope
                self.assertNotIn(NA_OB, unresolved)
                self.assertEqual(ids("範囲未解決", term=APPROVED_OB.lower()), set())
                self.assertEqual(ids("RTL 不足", term=APPROVED_OB.lower()), set())
                self.assertEqual(ids("範囲未解決", term="no-such-text"), set())
                self.assertEqual(get("matrix", flag="RTL 不足")["total"], len(rtl))
                self.assertEqual(get("matrix", flag="範囲未解決")["total"], len(unresolved))
                counts = get("matrix-coverage")["summary"]["counts"]
                self.assertEqual((counts["evaluated"], counts["passed"]), (0, 0))               # blocked/no runs never promote to PASS


if __name__ == "__main__":
    unittest.main()

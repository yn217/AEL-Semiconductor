import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import eda_adapter as adapter

CAP = dict(adapterId="a", supportedToolVersions=["1.0"], formatVersions=["csv"])
CTX = dict(snapshotId="s1", profileId="p", instances=["top.u"], references=["REQ-1"])
HEAD = "metric,value,unit,instance,requirementId\n"


def make(rows):
    data = (HEAD + rows).encode()
    manifest = dict(importId="i1", runId="r1", adapterId="a", toolVersion="1.0", snapshotId="s1", profileId="p",
                    inputArtifacts=[dict(artifactRef="A1", relativePath="r.csv", byteLength=len(data),
                                         sha256=hashlib.sha256(data).hexdigest(), format="csv")])
    return manifest, {"r.csv": data}


class EdaAdapterTests(unittest.TestCase):
    def run_import(self, rows="delay,1,ns,top.u,REQ-1\n", store=None, cap=CAP, ctx=CTX, **kw):
        manifest, files = make(rows)
        return adapter.import_report(manifest, files, cap, ctx, {} if store is None else store, **kw)

    def test_commit_walks_all_states_and_keeps_units(self):
        store = {}
        r = self.run_import(store=store, rows="delay,1500,ps,top.u,REQ-1\n")
        self.assertEqual(r["stages"], list(adapter.STATES))
        self.assertEqual(r["state"], "committed")
        rec = r["records"][0]
        self.assertEqual((rec["originalValue"], rec["originalUnit"]), ("1500", "ps"))
        self.assertEqual(float(rec["normalizedValue"]), 1.5e-9)
        self.assertIn("r1", store)

    def test_dry_run_leaves_store_untouched(self):
        store = {}
        r = self.run_import(store=store, dry_run=True)
        self.assertEqual(r["state"], "committed")
        self.assertEqual(store, {})

    def test_partial_preserves_raw_refs_and_out_of_scope(self):
        r = self.run_import(rows="delay,1,ns,top.u,REQ-1\nx,n/a,ns,top.u,REQ-1\ny,1,bogus,top.u,REQ-1\nz,1,ns,other,REQ-1\n")
        self.assertEqual(r["state"], "partial")
        self.assertEqual([o["reason"] for o in r["outOfScope"]], ["unit", "unit", "instance"])
        self.assertEqual(r["rawArtifacts"][0]["artifactRef"], "A1")
        self.assertEqual(len(r["records"]), 1)

    def test_truncated_not_accepted(self):
        r = self.run_import(complete=False)
        self.assertEqual((r["state"], r["complete"]), ("failed", False))
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        files["r.csv"] = files["r.csv"][:-5]
        r = adapter.import_report(manifest, files, CAP, CTX, {})
        self.assertEqual(r["diagnostics"][0]["code"], "truncated")

    def test_validation_order_and_failures(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        manifest["inputArtifacts"][0]["relativePath"] = "../r.csv"
        r = adapter.import_report(manifest, {"../r.csv": files["r.csv"]}, CAP, CTX, {})
        self.assertEqual(r["diagnostics"][0]["code"], "path")
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        r = adapter.import_report(manifest, files, CAP, CTX, {}, max_bytes=3)
        self.assertEqual(r["diagnostics"][0]["code"], "capacity")
        files["r.csv"] = files["r.csv"].replace(b"1,", b"2,")
        self.assertEqual(adapter.import_report(manifest, files, CAP, CTX, {})["diagnostics"][0]["code"], "hash")
        bad = dict(CAP, supportedToolVersions=["9"])
        self.assertEqual(adapter.import_report(manifest, files, bad, CTX, {})["diagnostics"][0]["code"], "hash")

    def test_unsupported_version_and_format(self):
        r = self.run_import(cap=dict(CAP, supportedToolVersions=["2.0"]))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")
        r = self.run_import(cap=dict(CAP, formatVersions=["xml"]))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")

    def test_bad_header_fails_at_parse(self):
        manifest, _ = make("")
        data = b"a,b\n1,2\n"
        manifest["inputArtifacts"][0].update(byteLength=len(data), sha256=hashlib.sha256(data).hexdigest())
        r = adapter.import_report(manifest, {"r.csv": data}, CAP, CTX, {})
        self.assertEqual((r["state"], r["failedStage"]), ("failed", "parsed"))

    def test_snapshot_profile_and_reference_mismatch(self):
        self.assertEqual(self.run_import(ctx=dict(CTX, snapshotId="s2"))["diagnostics"][0]["code"], "snapshot-profile")
        self.assertEqual(self.run_import(ctx=dict(CTX, profileId="q"))["state"], "failed")
        r = self.run_import(ctx=dict(CTX, references=[]))
        self.assertEqual(r["diagnostics"][0]["code"], "reference")

    def test_failure_does_not_store(self):
        store = {}
        self.run_import(store=store, ctx=dict(CTX, snapshotId="s2"))
        self.assertEqual(store, {})

    def test_idempotent_and_conflict(self):
        store = {}
        first = self.run_import(store=store)
        again = self.run_import(store=store)
        self.assertEqual((again["status"], again["replayed"], again["state"]), (200, True, "committed"))
        self.assertEqual(len(store), 1)
        other = "delay,2,ns,top.u,REQ-1\n"
        manifest, files = make(other)
        conflict = adapter.import_report(manifest, files, CAP, CTX, store)
        self.assertEqual(conflict["status"], 409)
        self.assertEqual(store["r1"]["manifestDigest"], first["manifestDigest"])
        self.assertEqual(adapter.import_report(manifest, files, CAP, CTX, store, dry_run=True)["status"], 409)

    def test_old_snapshot_is_history_not_current(self):
        r = self.run_import()
        self.assertEqual(adapter.judgment(r, CTX), "current")
        self.assertEqual(adapter.judgment(r, dict(CTX, snapshotId="s2")), "history")
        self.assertEqual(adapter.judgment(r, dict(CTX, profileId="q")), "history")
        part = self.run_import(rows="x,n/a,ns,top.u,REQ-1\n")
        self.assertEqual(adapter.judgment(part, CTX), "unknown")
        self.assertEqual(adapter.judgment(self.run_import(complete=False), CTX), "unknown")

    def test_unknown_metric_value_never_zero(self):
        r = self.run_import(rows="m,,ns,top.u,REQ-1\n")
        self.assertEqual(r["records"], [])
        self.assertEqual(r["outOfScope"][0]["reason"], "unit")


if __name__ == "__main__":
    unittest.main()

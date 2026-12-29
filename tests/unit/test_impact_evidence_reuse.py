import copy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evidence
import impact_evidence_reuse as reuse


def model(root, snapshot):
    records = {
        "REQ": dict(id="REQ", kind="Requirement", applicability=dict(profiles=["p"]), text="empty"),
        "OB": dict(id="OB", kind="VerificationObligation", profileId="p", requirementId="REQ"),
        "PAT": dict(id="PAT", kind="VerificationPattern", profiles=["p"],
                    expected=[dict(id="CP", obligationRefs=["OB"])]),
        "LOG": dict(id="LOG", kind="Artifact", artifactKind="log", profiles=["p"]),
        "CMD": dict(id="CMD", kind="Artifact", artifactKind="log", profiles=["p"]),
        "RUN": dict(id="RUN", kind="EvidenceRun", runId="R", profileId="p", provenance="imported",
                    artifacts=["LOG", "CMD"], commandArtifactId="CMD",
                    results=[dict(patternId="PAT", checkpointId="CP", status="pass", artifactId="LOG")]),
    }
    m = SimpleNamespace(root=root, snapshot_id=snapshot, profile="p", profiles={"p": dict(id="p")},
                        config=dict(projectId="P"), records=records, stale=set(),
                        sources={k: SimpleNamespace(hash=k.lower() * 32) for k in ("LOG", "CMD")},
                        runs={"RUN": "current"}, command_checks={"RUN": "matched"})
    records["RUN"]["inputs"] = dict(evidence.input_digests(m), commandDigest="c" * 64)
    return m


class EvidenceReuseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = model(self.root, "old")
        self.new = model(self.root, "new")

    def test_candidate_requires_review_and_never_inherits_pass(self):
        a = reuse.read_review(self.old, self.new, "RUN")
        self.assertEqual(a["applicability"], "REUSE_CANDIDATE")
        self.assertFalse(a["currentPass"])
        self.assertFalse((self.root / ".sael").exists())
        args = dict(expected_digest=a["bindingDigest"], expected_version=0, request_id="one",
                    actor="reviewer", decision="approved", reason="Reviewed all dependencies")
        with self.assertRaisesRegex(ValueError, "Only an approved review"):
            reuse.record_review(self.old, self.new, "RUN", **dict(args, decision="revoked", request_id="early"))
        with self.assertRaises(ValueError):
            reuse.record_review(self.old, self.new, "RUN", **args)
        args.update(basis={k: "reviewed " + k for k in reuse.BASIS_FIELDS}, dependency_complete=True,
                    unresolved_scope=[], frontier=[])
        review = reuse.record_review(self.old, self.new, "RUN", **args)
        self.assertEqual(reuse.record_review(self.old, self.new, "RUN", **args), review)
        approved = reuse.read_review(self.old, self.new, "RUN")
        self.assertEqual(approved["applicability"], "REUSED_APPROVED")
        self.assertFalse(approved["currentPass"])
        self.assertFalse(approved["review"]["identityVerified"])
        with self.assertRaises(ValueError):
            reuse.record_review(self.old, self.new, "RUN", **dict(args, request_id="two"))
        reuse.record_review(self.old, self.new, "RUN", expected_digest=a["bindingDigest"], expected_version=1,
                            request_id="three", actor="reviewer", decision="revoked", reason="Recheck")
        self.assertEqual(reuse.read_review(self.old, self.new, "RUN")["applicability"], "REUSE_CANDIDATE")

    def test_direct_change_stale_global_change_pending(self):
        self.new.records["REQ"]["text"] = "changed"
        self.assertEqual(reuse.assess(self.old, self.new, "RUN")["applicability"], "STALE")
        self.new.records["REQ"]["text"] = "empty"
        self.new.records["OTHER"] = dict(id="OTHER", kind="Component", name="other")
        # Published models are immutable; reset the memoized projection in this fixture.
        del self.new._impact_reuse_inputs
        self.assertEqual(reuse.assess(self.old, self.new, "RUN")["applicability"], "PENDING_RECHECK")

    def test_review_pages_cover_full_binding_and_reject_stale_digest(self):
        result = reuse.assess(self.old, self.new, "RUN")
        digest = result["bindingDigest"]
        expected = list(result["binding"]["dependencySet"]["records"].items())
        first = reuse.review_page(result, digest, "records", 0, limit=2)
        self.assertEqual(first["total"], len(expected))
        second = reuse.review_page(result, digest, "records", first["nextOffset"], limit=100)
        self.assertEqual(first["items"] + second["items"], expected)
        self.assertIsNone(second["nextOffset"])
        self.assertTrue(reuse.review_page(result, digest, "artifacts", 0)["items"])
        for section, offset, binding in [("records", -1, digest), ("unknown", 0, digest),
                                         ("records", 0, "stale")]:
            with self.assertRaises(ValueError):
                reuse.review_page(result, binding, section, offset)

    def test_missing_evidence_or_unverified_command_cannot_be_approved(self):
        self.old.command_checks.clear()
        self.assertEqual(reuse.assess(self.old, self.new, "RUN")["reasons"], ["command_unverified"])
        self.old.command_checks["RUN"] = "matched"
        del self.new.sources["LOG"]
        self.assertEqual(reuse.assess(self.old, self.new, "RUN")["applicability"], "UNKNOWN")

    def test_snapshot_profile_and_run_identity_bound(self):
        a = reuse.assess(self.old, self.new, "RUN")
        self.new.snapshot_id = "newer"
        self.assertNotEqual(a["bindingDigest"], reuse.assess(self.old, self.new, "RUN")["bindingDigest"])
        self.new.profile = "other"
        with self.assertRaises(ValueError):
            reuse.assess(self.old, self.new, "RUN")
        self.new.profile = "p"
        self.new.records["RUN"] = copy.deepcopy(self.new.records["RUN"])
        self.new.records["RUN"]["results"][0]["status"] = "fail"
        self.assertIn("old_run_missing_or_modified", reuse.assess(self.old, self.new, "RUN")["reasons"])

    def test_incomplete_proof_rejected(self):
        a = reuse.assess(self.old, self.new, "RUN")
        args = dict(expected_digest=a["bindingDigest"], expected_version=0, request_id="one", actor="reviewer",
                    decision="approved", reason="Reviewed", basis={k: "reviewed" for k in reuse.BASIS_FIELDS},
                    dependency_complete=True, unresolved_scope=["unknown"], frontier=[])
        with self.assertRaises(ValueError):
            reuse.record_review(self.old, self.new, "RUN", **args)
        self.assertFalse((self.root / ".sael").exists())

    def test_changed_profile_input_requires_explicit_change_proof(self):
        self.new.records["OTHER"] = dict(id="OTHER", kind="Component", name="unrelated")
        a = reuse.assess(self.old, self.new, "RUN")
        self.assertEqual(a["applicability"], "PENDING_RECHECK")
        args = dict(expected_digest=a["bindingDigest"], expected_version=0, request_id="review",
                    actor="reviewer", decision="approved", reason="Reviewed scope",
                    basis={k: "reviewed " + k for k in reuse.BASIS_FIELDS}, dependency_complete=True,
                    unresolved_scope=[], frontier=[])
        with self.assertRaises(ValueError):
            reuse.record_review(self.old, self.new, "RUN", **args)
        reuse.record_review(self.old, self.new, "RUN", **args,
                            input_change_basis={"specDigest": "Reviewed unrelated component and negative dependencies"})
        self.assertEqual(reuse.read_review(self.old, self.new, "RUN")["applicability"], "REUSED_APPROVED")

    def test_changed_linked_artifact_blocks_reuse(self):
        for m in (self.old, self.new):
            m.records["ANCH"] = dict(id="ANCH", kind="Anchor", artifact="RTL")
            m.records["RTL"] = dict(id="RTL", kind="Artifact", artifactKind="rtl", profiles=["p"])
            m.records["REQ"]["sourceAnchors"] = ["ANCH"]
            m.sources["RTL"] = SimpleNamespace(hash="old")
            m.resolved = {"ANCH"}
        self.new.sources["RTL"] = SimpleNamespace(hash="new")
        self.old.records["RUN"]["inputs"] = dict(evidence.input_digests(self.old), commandDigest="c" * 64)
        self.new.records["RUN"] = copy.deepcopy(self.old.records["RUN"])
        a = reuse.assess(self.old, self.new, "RUN")
        self.assertEqual(a["applicability"], "STALE")
        self.assertIn("RTL", a["changedDependencies"])
        self.assertIsNone(a["bindingDigest"])


if __name__ == "__main__":
    unittest.main()

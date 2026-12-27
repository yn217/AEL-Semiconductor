import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader

PATTERN = {"id": "VP-1", "kind": "VerificationPattern",
           "stimulus": [{"id": "S1"}, {"id": "A"}, {"id": "B"}, {"id": "C"}],
           "expected": [{"id": "CP1", "expected": "wr_accept=0", "observables": ["wr_accept"]},
                        {"id": "CP2", "expected": "TBD", "observables": ["wr_ptr"]}]}


def step(ref, **kw):
    d = {"stepRef": ref, "domainRef": "clk", "eventRef": "e", "offset": 0, "repeat": 1, "dependsOn": []}
    d.update(kw)
    return d


def bind(cp="CP1", **kw):
    d = {"patternRef": "VP-1", "checkpointRef": cp, "signalRefs": ["wr_accept"], "phase": "sample",
         "checkerAnchorRefs": [], "expectedOrigin": "spec", "sourceAnchorRefs": ["SRC-1"]}
    d.update(kw)
    return d


RESOLVED = dict(PATTERN, expected=PATTERN["expected"][:1])


def codes(detail, pattern=PATTERN):
    r = model_loader.inspect_pattern_detail(pattern, detail)
    return r, {d["code"] for d in r["diagnostics"]}


class PatternDetailTests(unittest.TestCase):
    def test_valid_not_executed_and_tbd_stays_draft(self):
        r, c = codes({"stepSchedules": [step("A"), step("B", dependsOn=["A"])],
                      "observationBindings": [bind()]})
        self.assertFalse(r["executable"])
        self.assertEqual(c, {"expected-tbd-draft"})
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(PATTERN["expected"][1]["expected"], "TBD")

    def test_cycle_unknown_step_repeat(self):
        _, c = codes({"stepSchedules": [step("A", dependsOn=["B"]), step("B", dependsOn=["A"]),
                                        step("C", dependsOn=["Z"], repeat=0)]})
        self.assertTrue({"dependency-cycle", "unknown-step", "repeat-not-positive"} <= c)

    def test_cross_domain_offset(self):
        _, c = codes({"stepSchedules": [step("A"), step("B", domainRef="other", offset=2, dependsOn=["A"])]})
        self.assertIn("cross-domain-offset", c)

    def test_natural_repeat_is_manual_unknown(self):
        r, _ = codes({"stepSchedules": [step("A", repeat="until full")]})
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(len(r["manualReview"]), 1)

    def test_unsupported_attribute_kept_unknown(self):
        r, _ = codes({"stepSchedules": [step("A", toolOpt=1)], "observationBindings": [bind(extra=1)]})
        self.assertEqual(len(r["unknownAttributes"]), 2)
        self.assertEqual(r["status"], "unknown")

    def test_binding_errors(self):
        _, c = codes({"observationBindings": [bind("NOPE", patternRef="X", phase="")]},
                     {"id": "VP-1", "expected": PATTERN["expected"]})
        self.assertTrue({"pattern-ref-mismatch", "unknown-checkpoint", "expected-time-missing",
                         "observation-only"} <= c)

    def test_stimulus_only(self):
        r, c = codes({"stepSchedules": [step("A")]}, {"id": "VP-1", "stimulus": [{"id": "S1"}, {"id": "A"}]})
        self.assertIn("stimulus-only", c)
        self.assertEqual(r["status"], "unknown")

    def test_extension_step_refs_checked_against_stimulus(self):
        r, c = codes({"stepSchedules": [step("NOPE"), step("NOPE"), step("A")]})
        self.assertTrue({"unknown-step", "duplicate-step"} <= c)
        self.assertEqual(r["status"], "invalid")

    def test_top_level_pattern_ref_and_unknown_attribute(self):
        r, c = codes({"patternRef": "OTHER", "toolOpt": 1, "stepSchedules": [step("A")],
                      "observationBindings": [bind()]})
        self.assertIn("pattern-ref-mismatch", c)
        self.assertEqual(r["unknownAttributes"], [{"ref": "VP-1", "attribute": "toolOpt"}])
        self.assertEqual(r["status"], "invalid")

    def test_tbd_is_draft_only_and_rejected_when_approved(self):
        pattern = {"id": "VP-1", "stimulus": [{"id": "S1"}],
                   "expected": [{"id": "CP1", "expected": "未定", "observables": ["x"]}]}
        detail = {"observationBindings": [bind()]}
        r, c = codes(detail, dict(pattern, lifecycle="draft"))
        self.assertEqual((c, r["status"]), ({"expected-tbd-draft"}, "unknown"))
        r, c = codes(detail, dict(pattern, lifecycle="approved"))
        self.assertIn("tbd-approved", c)
        self.assertEqual(r["status"], "invalid")

    def test_unknown_phase_and_unstated_basis_are_unknown(self):
        for b in (bind(phase="bogus"), bind(sourceAnchorRefs=[]), bind(expectedOrigin="guess")):
            r, _ = codes({"observationBindings": [b]})
            self.assertEqual(r["status"], "unknown")

    def test_pattern_version_and_profile_checked_when_given(self):
        detail = {"snapshotId": "s1", "profileId": "p1", "stepSchedules": [step("A")],
                  "observationBindings": [bind()]}
        inspect = model_loader.inspect_pattern_detail
        self.assertEqual(inspect(RESOLVED, detail, snapshot="s1", profile="p1")["status"], "checked")
        r = inspect(RESOLVED, detail, snapshot="s2", profile="p1")
        self.assertEqual(r["status"], "invalid")
        self.assertIn("snapshot-mismatch", {d["code"] for d in r["diagnostics"]})
        r = inspect(PATTERN, {"stepSchedules": [step("A")], "observationBindings": [bind()]}, snapshot="s1")
        self.assertEqual(r["status"], "unknown")

    def test_validate_rejects_approved_tbd_pattern(self):
        path = Path(__file__).resolve().parents[1] / "examples/sync_fifo/.sael/patterns/VP-FIFO-003-01.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["lifecycle"] = "approved"
        record["expected"][0]["expected"] = "TBD"
        with self.assertRaisesRegex(ValueError, "TBD"):
            model_loader.validate(record)

    def assert_invalid(self, detail):
        r, _ = codes(detail)
        self.assertEqual(r["status"], "invalid")
        self.assertTrue(r["schemaErrors"])
        self.assertFalse(r["executable"])
        return r

    def test_schema_missing_required_step_key(self):
        for key in ("stepRef", "domainRef", "eventRef", "offset", "repeat", "dependsOn"):
            s = step("A")
            del s[key]
            self.assert_invalid({"stepSchedules": [s]})

    def test_schema_missing_required_binding_key(self):
        for key in ("patternRef", "checkpointRef", "signalRefs", "phase", "checkerAnchorRefs",
                    "expectedOrigin", "sourceAnchorRefs"):
            b = bind()
            del b[key]
            self.assert_invalid({"observationBindings": [b]})

    def test_schema_wrong_types(self):
        self.assert_invalid({"observationBindings": [bind(signalRefs="wr_accept")]})
        self.assert_invalid({"observationBindings": [bind(sourceAnchorRefs=None)]})
        self.assert_invalid({"stepSchedules": [step("A", dependsOn="B")]})
        self.assert_invalid({"stepSchedules": [step("A", offset=1.5)]})
        self.assert_invalid({"stepSchedules": [step("A", offset=True)]})
        self.assert_invalid({"stepSchedules": [step("A", repeat=[1])]})
        self.assert_invalid({"stepSchedules": [step("A", parallelGroup=3)]})
        self.assert_invalid({"stepSchedules": ["A"]})
        self.assert_invalid({"stepSchedules": {}})

    def test_negative_offset_is_not_invented_as_error(self):
        r, c = codes({"stepSchedules": [step("A", offset=-3)], "observationBindings": [bind()]}, RESOLVED)
        self.assertEqual(r["status"], "checked")
        self.assertNotIn("cross-domain-offset", c)

    def test_zero_offset_across_domains_allowed(self):
        _, c = codes({"stepSchedules": [step("A"), step("B", domainRef="other", dependsOn=["A"])]})
        self.assertNotIn("cross-domain-offset", c)

    def test_boundary_repeat(self):
        _, c = codes({"stepSchedules": [step("A", repeat=1)]})
        self.assertNotIn("repeat-not-positive", c)
        _, c = codes({"stepSchedules": [step("A", repeat=-1)]})
        self.assertIn("repeat-not-positive", c)

    def test_version_and_profile_are_not_modelled_here(self):
        r, _ = codes({"stepSchedules": [step("A", profile="p1", snapshotId="s1")]})
        self.assertEqual({u["attribute"] for u in r["unknownAttributes"]}, {"profile", "snapshotId"})
        self.assertEqual(r["status"], "unknown")
        params = model_loader.inspect_pattern_detail.__code__.co_varnames[:2]
        self.assertEqual(params, ("pattern", "detail"))

    def test_tbd_in_extension_is_draft_unknown_and_rejected_when_approved(self):
        base = {"id": "VP-1", "stimulus": [{"id": "A"}],
                "expected": [{"id": "CP1", "expected": "wr_accept=0", "observables": ["x"]}]}
        detail = {"stepSchedules": [step("A", domainRef="TBD")],
                  "observationBindings": [bind(signalRefs=["TBD"])]}
        r, c = codes(detail, base)
        self.assertTrue({"tbd-draft"} <= c)
        self.assertEqual(r["status"], "unknown")
        r, c = codes(detail, dict(base, lifecycle="approved"))
        self.assertIn("tbd-approved", c)
        self.assertEqual(r["status"], "invalid")

    def test_missing_expected_value_is_unknown_and_zero_is_kept(self):
        r, c = codes({"observationBindings": [bind()]},
                     {"id": "VP-1", "stimulus": [{"id": "A"}], "expected": [{"id": "CP1"}]})
        self.assertIn("expected-value-missing", c)
        self.assertEqual(r["status"], "unknown")
        _, c = codes({"observationBindings": [bind()]},
                     {"id": "VP-1", "stimulus": [{"id": "A"}], "expected": [{"id": "CP1", "expected": 0}]})
        self.assertNotIn("expected-value-missing", c)

    def test_natural_repeat_needs_end_condition(self):
        _, c = codes({"stepSchedules": [step("A", repeat="until full")]})
        self.assertIn("end-condition-missing", c)
        _, c = codes({"stepSchedules": [step("A", repeat="until full", endCondition="full")]})
        self.assertNotIn("end-condition-missing", c)

    def test_provenance_fields_are_typed(self):
        prov = {"instanceRef": "u0", "artifactDigest": "sha256:ab", "sourceRef": "SRC-1",
                "approvalState": "draft", "sourceAnchorRefs": ["SRC-1"]}
        r, _ = codes({"stepSchedules": [step("A", **prov)], "observationBindings": [bind(instanceRef="u0")]},
                     RESOLVED)
        self.assertEqual((r["status"], r["unknownAttributes"]), ("checked", []))
        self.assert_invalid({"observationBindings": [bind(instanceRef=3)]})

    def test_referenced_signals_and_anchors_must_resolve_when_catalog_given(self):
        known = {"wr_accept", "SRC-1"}
        detail = {"observationBindings": [bind()]}
        r = model_loader.inspect_pattern_detail(PATTERN, detail, known_refs=known)
        self.assertNotIn("unresolved-ref", {d["code"] for d in r["diagnostics"]})
        r = model_loader.inspect_pattern_detail(PATTERN, detail, known_refs={"SRC-1"})
        self.assertEqual(r["status"], "invalid")
        self.assertIn("unresolved-ref", {d["code"] for d in r["diagnostics"]})

    def test_schema_is_valid_json(self):
        p = Path(__file__).resolve().parents[1] / "contracts" / "schemas" / "verification-pattern-detail-candidate.schema.json"
        self.assertIn("stepSchedules", json.loads(p.read_text(encoding="utf-8"))["properties"])


if __name__ == "__main__":
    unittest.main()

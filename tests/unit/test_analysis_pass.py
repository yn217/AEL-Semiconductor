"""SEC-016 candidate tests with fictional FIFO fixture and no AI/API."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import analysis_pass as ap

SRC = {"kind": "source", "id": "S1", "text": "Write受理時はPointerを更新する。ただし最終アドレスの場合は先頭に戻る。Reset中はWrite要求を受理しない。"}
BASE = [SRC, {"kind": "term", "id": "T1"}, {"kind": "perspective", "id": "P-EXC"},
        {"kind": "contract", "id": "C1"}, {"kind": "budget", "tokens": 1000}]


def plan(**kw):
    a = dict(spec_version="V1", scope_digest="sha256-x", expected_set_ref="SET-001",
             profiles=["MODEL-A", "MODEL-B", "MODEL-C"], prompt_rev="PROMPT-1", seg_rev="SEG-1",
             max_passes=10, high_risk_set_ref="SET-HR")
    a.update(kw)
    return ap.plan_passes("PLAN-001", **a)


def done(p):
    return replace(p, state="COMPLETED")


class T(unittest.TestCase):
    def test_ab_same_expected_set_and_unrun_visible(self):
        r = plan()
        ps = {p.passId: p for p in r["passes"]}
        self.assertEqual(ps["EXTRACT-A"].expectedObligationSetRef, ps["EXTRACT-B"].expectedObligationSetRef)
        self.assertEqual(ps["EXTRACT-A"].scopeDigest, ps["EXTRACT-B"].scopeDigest)
        self.assertTrue(all(p.state == "PLANNED" for p in r["passes"]))
        self.assertNotEqual(ps["EXTRACT-C"].expectedObligationSetRef, "SET-001")

    def test_limit_reports_unresolved(self):
        r = plan(max_passes=2)
        self.assertTrue(r["limitReached"])
        self.assertEqual(r["unresolvedPasses"], ["EXTRACT-C", "DIFF-D"])

    def test_package_rejects_prior_results(self):
        for k in sorted(ap.FORBIDDEN_KINDS):
            with self.assertRaises(ap.IsolationError):
                ap.build_package(BASE + [{"kind": k, "text": "x"}])
        with self.assertRaises(ap.IsolationError):
            ap.build_package(BASE + [{"kind": "term", "api_key": "x"}])

    def test_package_keeps_requirement_like_source(self):
        pk = ap.build_package(BASE, allowed_files=["b.md", "a.md"])
        self.assertIn(SRC, pk["items"])
        self.assertEqual(pk["manifest"]["allowedFiles"], ["a.md", "b.md"])
        self.assertEqual(pk["digest"], ap.build_package(BASE, allowed_files=["a.md", "b.md"])["digest"])

    def test_shared_output_access(self):
        self.assertEqual(ap.check_access(["w/out/A/r.json", "w/in/s.md"], ["w/out"]), ["w/out/A/r.json"])
        self.assertEqual(ap.check_access(["w/outside/x"], ["w/out"]), [])

    def test_manual_env_unverified_and_memory_unknown(self):
        pk = ap.build_package(BASE)
        a, b = plan()["passes"][:2]
        a = ap.prepare_pass(a, pk, session="DECLARED", enforced=False, other_profiles=["MODEL-B"])
        self.assertEqual(a.independence["isolationStatus"], "UNVERIFIED")
        self.assertEqual(a.independence["priorResultsAccess"], "DECLARED_NOT_ENFORCED")
        self.assertEqual(a.independence["externalMemory"], "UNKNOWN")
        self.assertEqual(a.independence["modelDiversity"], "DIFFERENT_MODEL")
        b2 = ap.prepare_pass(b, pk, session="DECLARED", enforced=True, external_memory="claimed",
                             other_profiles=["MODEL-B"])
        self.assertEqual(b2.independence["modelDiversity"], "SAME_MODEL")
        self.assertEqual(b2.independence["externalMemory"], "UNKNOWN")

    def test_differential_cannot_get_blind_package(self):
        d = plan()["passes"][-1]
        with self.assertRaises(ap.IsolationError):
            ap.prepare_pass(d, ap.build_package(BASE), session="DECLARED", enforced=True)

    def test_retry_not_counted_and_only_independent_counted(self):
        pk = ap.build_package(BASE)
        a, b, c, d = plan()["passes"]
        a = done(ap.record_attempt(ap.record_attempt(ap.prepare_pass(a, pk, session="DECLARED", enforced=True), "AT1"), "AT2"))
        b = ap.prepare_pass(b, pk, session="DECLARED", enforced=True)
        c = done(ap.prepare_pass(c, pk, session="DECLARED", enforced=True))
        self.assertEqual(len(a.attempts), 2)
        self.assertEqual(ap.independent_pass_count([a, b, c, done(d)]), 1)

    def test_contaminated_pass_reclassified(self):
        pk = ap.build_package(BASE)
        a = done(ap.prepare_pass(plan()["passes"][0], pk, session="DECLARED", enforced=True))
        q = ap.reclassify_if_contaminated(a, ["w/out/B/r.json"])
        self.assertEqual((q.state, q.mode), ("QUARANTINED", "DIFFERENTIAL_REVIEW"))
        self.assertEqual(ap.independent_pass_count([q]), 0)
        self.assertIs(ap.reclassify_if_contaminated(a, []), a)

    def test_resume_keeps_isolation(self):
        pk = ap.build_package(BASE)
        a = ap.prepare_pass(plan()["passes"][0], pk, session="DECLARED", enforced=True)
        self.assertEqual(ap.resume(replace(a, state="INTERRUPTED"), pk).state, "RUNNING")
        with self.assertRaises(ap.IsolationError):
            ap.resume(a, ap.build_package(BASE + [{"kind": "term", "id": "T2"}]))
        for state in ("QUARANTINED", "STALE", "COMPLETED"):
            with self.assertRaises(ap.IsolationError):
                ap.resume(replace(a, state=state), pk)
        contaminated = ap.reclassify_if_contaminated(a, ["prior output"])
        with self.assertRaises(ap.IsolationError):
            ap.resume(replace(contaminated, state="INTERRUPTED"), pk)

    def test_stale_on_spec_change(self):
        out = ap.mark_stale(plan()["passes"], "V2")
        self.assertTrue(all(p.state == "STALE" for p in out))
        self.assertTrue(all(p.state == "PLANNED" for p in ap.mark_stale(plan()["passes"], "V1")))

    def test_negative_review_blind_vs_compare(self):
        n = ap.Pass("NEG-1", "PLAN-001", "NEGATIVE_REVIEW", "s", "SET-001", "I", "M", "P", "S", "V1",
                    ap.independence_record(package_denied=True, session="DECLARED", model_relation="UNKNOWN", enforced=True))
        self.assertTrue(ap.negative_review_stage(n, "BLIND").independence["blindInput"])
        self.assertFalse(ap.negative_review_stage(n, "COMPARE").independence["blindInput"])

    def test_fifo_one_sided_fold_and_inference(self):
        rs = ap.ResultSet()
        exp = {"SET-001": {("S1", "PTR"), ("S1", "WRAP"), ("S1", "RESET")}, "SET-HR": {("S1", "WRAP"), ("S1", "HOLD")}}
        rs.add("EXTRACT-A", ("S1", "PTR"), {"ref": "A1", "basis": "EXPLICIT"})
        rs.add("EXTRACT-A", ("S1", "RESET"), {"ref": "A2", "basis": "EXPLICIT"})
        for o, r in [(("S1", "PTR"), "B1"), (("S1", "WRAP"), "B2"), (("S1", "RESET"), "B3")]:
            rs.add("EXTRACT-B", o, {"ref": r, "basis": "EXPLICIT"})
        rs.add("EXTRACT-C", ("S1", "HOLD"), {"ref": "C1", "basis": "INFERRED"})
        h = rs.handoff([done(p) for p in plan()["passes"][:2]], exp)
        self.assertEqual(h["rows"][("S1", "WRAP")], ["EXTRACT-B"])
        self.assertEqual(h["rows"][("S1", "PTR")], ["EXTRACT-A", "EXTRACT-B"])
        with self.assertRaises(ValueError):
            rs.accept("EXTRACT-C", ("S1", "HOLD"), "C1", as_explicit=True)
        rs.accept("EXTRACT-C", ("S1", "HOLD"), "C1")

    def test_partial_pass_not_full(self):
        rs = ap.ResultSet()
        exp = {"SET-001": {("S", 1), ("S", 2)}, "SET-HR": {("S", 2)}}
        a, b, c = [done(p) for p in plan()["passes"][:3]]
        info = rs.comparable([a, c], exp)
        self.assertEqual(info["comparable"], {("S", 2)})
        self.assertTrue(info["perPass"]["EXTRACT-A"]["full"])
        self.assertFalse(info["perPass"]["EXTRACT-C"]["full"])
        stale = ap.mark_stale([a], "V2")
        self.assertEqual(rs.comparable(stale, exp)["excludedPasses"], ["EXTRACT-A"])

    def test_zero_findings_not_completeness(self):
        r = ap.additional_pass_decision(new_valid_requirements=0, passes_run=3, max_passes=3)
        self.assertTrue(r["stopCandidate"])
        self.assertFalse(r["completenessClaim"])
        self.assertTrue(r["unresolvedMustBeShown"])

    def test_scale_example(self):
        r = ap.obligation_pass_count(8420, 30, full_passes=2, partial_fraction=0.1, partial_passes=1)
        self.assertEqual((r["obligations"], r["fullPassObligations"], r["partialPassObligations"], r["total"]),
                         (252600, 505200, 25260, 530460))


if __name__ == "__main__":
    unittest.main()

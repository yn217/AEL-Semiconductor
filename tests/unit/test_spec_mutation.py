import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import spec_mutation as m

A = "!Reset && !Full && WR_REQ ならWrite受理。"
G = dict(family_id="FIFO-FAMILY-01", base_ref="FIFO-001")


def gen(op, text=A, seed=1, **p):
    return m.generate(text, op, seed, params=p, **G)


class MutationTests(unittest.TestCase):
    def test_scope_bound_ids_and_blind_collisions(self):
        a = gen("MUT-031", condition="!Reset")
        b = m.generate(A, "MUT-031", 1, "OTHER", "OTHER", params={"condition": "!Reset"})
        self.assertNotEqual(a["mutationId"], b["mutationId"])
        with self.assertRaises(ValueError):
            m.mixed_blind_set([a, b], [], 1)
        with self.assertRaises(ValueError):
            m.score([a, a], {})
        with self.assertRaises(ValueError):
            m.score([a], {"unknown": "KILLED"})

    def test_registry_has_50_operators(self):
        self.assertEqual(sorted(m.REGISTRY), ["MUT-%03d" % n for n in range(1, 51)])
        self.assertEqual(m.REGISTRY["MUT-031"]["name"], "Reset Condition Deletion")
        self.assertEqual(m.REGISTRY["MUT-050"]["name"], "Contradictory Requirement")
        for op in m.REGISTRY.values():
            for k in ("revision", "targetType", "preconditions", "expectedDiff", "naReasons", "oracle", "evaluationModes"):
                self.assertTrue(op[k])

    def test_reset_condition_deletion_and_source_unchanged(self):
        before = A
        r = gen("MUT-031", condition="!Reset")
        self.assertEqual(r["validity"], "VALID")
        self.assertNotIn("Reset", r["mutatedText"])
        self.assertIn("!Full && WR_REQ", r["mutatedText"])
        self.assertEqual(A, before)
        self.assertEqual(r["sourceDigest"], m.sha(A))
        self.assertIn("-!Reset", r["patch"])
        self.assertEqual(r["detectability"], "UNCERTAIN")

    def test_precondition_failure_is_not_applicable(self):
        r = gen("MUT-031", condition="!Nothing")
        self.assertEqual(r["validity"], "NOT_APPLICABLE")
        self.assertIsNone(r["mutatedText"])
        self.assertEqual(gen("MUT-009")["validity"], "NOT_APPLICABLE")

    def test_and_or_negation_boundary_comparison_max(self):
        self.assertIn("||", gen("MUT-005")["mutatedText"])
        self.assertIn("&&", gen("MUT-006", "a || b")["mutatedText"])
        self.assertIn("!WR_REQ", gen("MUT-004", condition="WR_REQ")["mutatedText"])
        self.assertNotIn("!WR", gen("MUT-004", "!WR_REQ", condition="!WR_REQ")["mutatedText"])
        self.assertNotEqual(gen("MUT-023", "count < 16")["mutatedText"], "count < 16")
        self.assertIn("<=", gen("MUT-024", "count < 16")["mutatedText"])
        self.assertEqual(gen("MUT-025", "max 255", value=255)["mutatedText"], "max 256")
        self.assertEqual(gen("MUT-025", "max 255", value=7)["validity"], "NOT_APPLICABLE")

    def test_equivalent_and_invalid(self):
        self.assertEqual(m.validity_of("A && B", "B && A")[0], "EQUIVALENT")
        self.assertEqual(m.validity_of("(A && B)", "(A &&")[0], "INVALID")
        self.assertEqual(m.validity_of("A", "A MUT-031 label")[0], "INVALID")

    def test_duplicate(self):
        r = gen("MUT-005", "a && b")
        out = m.mark_duplicates([r, dict(r, mutationId="M-other")])
        self.assertEqual([x["validity"] for x in out], ["VALID", "DUPLICATE"])

    def test_seed_reproducible(self):
        t = "a && b && c && d"
        self.assertEqual(gen("MUT-005", t, seed=3), gen("MUT-005", t, seed=3))
        outs = {gen("MUT-005", t, seed=s)["mutatedText"] for s in range(20)}
        self.assertGreater(len(outs), 1)

    def test_score_example_1000(self):
        recs, out = [], {}

        def add(n, validity, det, outcome=None):
            for _ in range(n):
                i = "M%d" % len(recs)
                recs.append({"mutationId": i, "validity": validity, "detectability": det})
                if outcome:
                    out[i] = outcome
        add(100, "EQUIVALENT", "UNCERTAIN")
        add(50, "INVALID", "UNCERTAIN")
        add(50, "VALID", "NOT_OBSERVABLE")
        for n, o in ((600, "KILLED"), (80, "PARTIAL"), (70, "SURVIVED"), (30, "UNRESOLVED")):
            add(n, "VALID", "DETECTABLE", o)
        add(20, "VALID", "DETECTABLE")
        s = m.score(recs, out)
        self.assertEqual(len(recs), 1000)
        self.assertEqual(s["denominator"], 800)
        self.assertEqual(s["counts"]["NOT_RUN"], 20)
        self.assertAlmostEqual(s["strictScore"], 0.75)
        self.assertAlmostEqual(s["judgedScore"], 600 / 750)
        self.assertEqual(s["excluded"]["NOT_OBSERVABLE"], 50)

    def test_score_zero_denominator_is_null(self):
        s = m.score([], {})
        self.assertIsNone(s["strictScore"])
        self.assertIsNone(s["judgedScore"])

    def test_uncertain_detectability_not_in_denominator(self):
        r = gen("MUT-005", "a && b")
        s = m.score([r], {r["mutationId"]: "KILLED"})
        self.assertEqual(s["denominator"], 0)
        self.assertEqual(s["excluded"]["UNCERTAIN_DETECTABILITY"], 1)
        r = m.adjudicate_detectability(r, "DETECTABLE", "internal conflict with REQ-2")
        self.assertEqual(m.score([r], {r["mutationId"]: "KILLED"})["strictScore"], 1.0)
        with self.assertRaises(ValueError):
            m.adjudicate_detectability(r, "DETECTABLE", "")

    def test_blind_package_has_no_hints(self):
        r = gen("MUT-031", condition="!Reset")
        pkg = m.blind_package(r)
        self.assertEqual(set(pkg), {"packageId", "text"})
        self.assertEqual(m.check_no_answer_in_package(pkg), [])
        self.assertTrue(m.check_no_answer_in_package(dict(pkg, operatorId="MUT-031")))
        with self.assertRaises(ValueError):
            m.blind_package(dict(r, mutatedText="text MUT-031 here"))
        with self.assertRaises(ValueError):
            m.blind_package(gen("MUT-009"))
        with self.assertRaises(ValueError):
            m.blind_package(m.generate(A, "MUT-005", 1, mode="DIFFERENTIAL_REVIEW", **G))

    def test_clean_control_mix_and_family_isolation(self):
        r = gen("MUT-031", condition="!Reset")
        pkgs, key = m.mixed_blind_set([r], [A], seed=5)
        self.assertEqual(len(pkgs), 2)
        self.assertEqual(sorted(k or "" for k in key.values()), ["", r["mutationId"]])
        self.assertEqual(m.check_family_isolation([r], {"FIFO-FAMILY-01": "train"}), [])
        self.assertTrue(m.check_family_isolation([r], {}))


if __name__ == "__main__":
    unittest.main()

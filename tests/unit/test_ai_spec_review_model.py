import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_spec_review as r


def plan(**kw):
    args = dict(snapshot_id="S1", profile_id="P1", source_unit_refs=["U2", "U1"],
                requirement_refs=["REQ-1"], case_refs=["C1", "C2"])
    args.update(kw)
    return r.build_plan(**args)


class ReviewModelTests(unittest.TestCase):
    def test_library_has_sr01_12_and_nine_auxiliary_rules(self):
        self.assertEqual(r.validate_library(), [])
        ids = [x["id"] for x in r.RULES]
        self.assertEqual(ids[:12], ["SR-%02d" % n for n in range(1, 13)])
        self.assertEqual(len([i for i in ids if i.startswith("AUX-")]), 10)
        for rule in r.RULES:
            for field in ("applicability", "requiredMaterials", "methods", "completion"):
                self.assertTrue(rule[field])

    def test_unspecified_facts_are_unknown_not_guessed(self):
        aux = [x for x in r.RULES if x["origin"] == "doc80-auxiliary"]
        self.assertTrue(all(x["methods"] == ["unknown"] and x["completion"] == "unknown" for x in aux))

    def test_library_errors(self):
        self.assertTrue(r.validate_library(r.RULES[:-1] + [r.RULES[0]]))
        self.assertTrue(r.validate_library(r.RULES[1:]))
        bad = copy.deepcopy(r.RULES)
        bad[0]["methods"] = ["magic"]
        self.assertTrue(r.validate_library(bad))
        with self.assertRaises(ValueError):
            r.rule_set_version(bad)

    def test_plan_is_deterministic_and_order_independent(self):
        self.assertEqual(plan(), plan(source_unit_refs=["U1", "U2"], case_refs=["C2", "C1"]))
        self.assertEqual(r.validate_plan(plan()), [])

    def test_plan_scope_changes_with_profile_and_snapshot(self):
        base = plan()
        self.assertNotEqual(base["scopeDigest"], plan(profile_id="P2")["scopeDigest"])
        self.assertNotEqual(base["scopeDigest"], plan(snapshot_id="S2")["scopeDigest"])

    def test_tampered_plan_rejected(self):
        p = plan()
        self.assertTrue(r.validate_plan(dict(p, requirementRefs=["REQ-9"])))
        self.assertTrue(r.validate_plan(dict(p, ruleSetVersion="0" * 64)))
        self.assertTrue(r.validate_plan({k: v for k, v in p.items() if k != "caseRefs"}))
        self.assertTrue(r.validate_plan(dict(p, extra=1)))
        with self.assertRaises(ValueError):
            r.issue_target_keys(dict(p, profileId="P2"))

    def test_keys_cover_all_targets_rules_and_default_unknown(self):
        keys = r.issue_target_keys(plan())
        self.assertEqual(len(keys), 3 * len(r.RULES))
        self.assertEqual(len({k["keyId"] for k in keys}), len(keys))
        self.assertTrue(all(k["applicability"] == "unknown" for k in keys))
        self.assertTrue(all(not r._errors("reviewTargetKey", k) for k in keys))

    def test_case_scoped_rules_expand_and_applicability_applied(self):
        keys = r.issue_target_keys(plan(), applicability={("REQ-1", "SR-06"): "applicable"},
                                   case_scoped_rules={"SR-06"})
        sr06 = [k for k in keys if k["ruleId"] == "SR-06" and k["targetId"] == "REQ-1"]
        self.assertEqual({k["caseRef"] for k in sr06}, {"C1", "C2"})
        self.assertTrue(all(k["applicability"] == "applicable" for k in sr06))
        self.assertEqual(len(keys), 3 * (len(r.RULES) - 1) + 3 * 2)

    def test_key_errors(self):
        with self.assertRaises(ValueError):
            r.issue_target_keys(plan(case_refs=[]), case_scoped_rules={"SR-06"})
        with self.assertRaises(ValueError):
            r.issue_target_keys(plan(), case_scoped_rules={"SR-99"})
        with self.assertRaises(ValueError):
            r.issue_target_keys(plan(), applicability={("U1", "SR-01"): "yes"})

    def test_expectation_scoped_keys_carry_case_and_expectation(self):
        exps = {"C1": ["E2", "E1"], "C2": ["E3"]}
        keys = r.issue_target_keys(plan(), applicability={("REQ-1", "SR-08"): "applicable"},
                                   case_scoped_rules={"SR-06"}, expectation_scoped_rules={"SR-08"},
                                   expectations=exps)
        sr08 = [k for k in keys if k["ruleId"] == "SR-08" and k["targetId"] == "REQ-1"]
        self.assertEqual({(k["caseRef"], k["expectationRef"]) for k in sr08},
                         {("C1", "E1"), ("C1", "E2"), ("C2", "E3")})
        self.assertTrue(all(k["applicability"] == "applicable" for k in sr08))
        self.assertEqual(len({k["keyId"] for k in keys}), len(keys))
        self.assertTrue(all(not r._errors("reviewTargetKey", k) for k in keys))
        sr06 = [k for k in keys if k["ruleId"] == "SR-06"]
        self.assertTrue(all("expectationRef" not in k for k in sr06))
        self.assertEqual(len(keys), 3 * (len(r.RULES) - 2) + 3 * 2 + 3 * 3)
        self.assertEqual(keys, r.issue_target_keys(
            plan(), applicability={("REQ-1", "SR-08"): "applicable"}, case_scoped_rules={"SR-06"},
            expectation_scoped_rules={"SR-08"}, expectations={"C2": ["E3"], "C1": ["E1", "E2"]}))

    def test_expectation_key_differs_by_expectation_and_profile(self):
        def sr08(p, exps):
            return [k["keyId"] for k in r.issue_target_keys(
                p, expectation_scoped_rules={"SR-08"}, expectations=exps) if k["ruleId"] == "SR-08"]
        a = sr08(plan(), {"C1": ["E1"], "C2": ["E1"]})
        b = sr08(plan(), {"C1": ["E9"], "C2": ["E1"]})
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, sr08(plan(profile_id="P2"), {"C1": ["E1"], "C2": ["E1"]}))

    def test_expectation_key_errors(self):
        ok = {"C1": ["E1"], "C2": ["E2"]}
        scoped = {"expectation_scoped_rules": {"SR-08"}}
        bad = [dict(expectations=None), dict(expectations={"C1": ["E1"]}),
               dict(expectations={"C1": ["E1"], "C2": []}),
               dict(expectations=dict(ok, C9=["E1"])),
               dict(expectations={"C1": ["E1", "E1"], "C2": ["E2"]}),
               dict(expectations={"C1": [""], "C2": ["E2"]}),
               dict(expectations={"C1": "E1", "C2": ["E2"]}),
               dict(expectations=ok, expectation_scoped_rules={"SR-99"})]
        for args in bad:
            with self.assertRaises(ValueError, msg=str(args)):
                r.issue_target_keys(plan(), **dict(scoped, **args))
        with self.assertRaises(ValueError):
            r.issue_target_keys(plan(case_refs=[]), expectations={}, **scoped)
        self.assertEqual(len(r.issue_target_keys(plan(), expectations=ok)), 3 * len(r.RULES))

    def test_profile_differs_in_key_id(self):
        a = r.issue_target_keys(plan())[0]
        b = r.issue_target_keys(plan(profile_id="P2"))[0]
        self.assertNotEqual(a["keyId"], b["keyId"])

    def test_model_cannot_invent_keys(self):
        keys = r.issue_target_keys(plan())
        self.assertTrue(r.accept_model_key(keys[0], keys))
        self.assertFalse(r.accept_model_key(dict(keys[0], keyId="f" * 64), keys))
        self.assertFalse(r.accept_model_key({"keyId": keys[0]["keyId"]}, keys))

    def test_rule_library_revision_blocks_reuse(self):
        p = plan()
        prior = {k: p[k] for k in ("snapshotId", "profileId", "ruleSetVersion", "scopeDigest")}
        self.assertTrue(r.reusable(prior, p))
        revised = copy.deepcopy(r.RULES)
        revised[0]["title"] = "改版"
        p2 = r.build_plan("S1", "P1", ["U2", "U1"], ["REQ-1"], ["C1", "C2"], rules=revised)
        self.assertNotEqual(p["ruleSetVersion"], p2["ruleSetVersion"])
        self.assertFalse(r.reusable(prior, p2))
        self.assertFalse(r.reusable(dict(prior, profileId="P2"), p))

    def test_budget_stop_is_partial_and_resumes_pending_keys(self):
        keys = r.issue_target_keys(plan())
        first = r.budget_slice(keys, [], 2)
        self.assertEqual(first["status"], "partial")
        self.assertEqual(first["batch"], [k["keyId"] for k in keys[:2]])
        self.assertEqual(first["remaining"], [k["keyId"] for k in keys[2:]])
        rest = r.budget_slice(keys, first["batch"], len(keys))
        self.assertEqual(rest["status"], "complete")
        self.assertEqual(rest["batch"], first["remaining"])
        self.assertEqual(r.budget_slice(keys, [], 0)["status"], "partial")

    def test_budget_errors(self):
        keys = r.issue_target_keys(plan())
        for bad in (-1, 1.5, True, "2"):
            with self.assertRaises(r.ReviewError, msg=repr(bad)):
                r.budget_slice(keys, [], bad)


if __name__ == "__main__":
    unittest.main()

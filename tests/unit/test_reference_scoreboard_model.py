import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from model_loader import check_reference_bindings, check_reference_scoreboard, preserve_unknown_attributes
import reference_scoreboard as sb

MODEL = {
    "id": "RM-1", "versionDigest": "sha256:" + "a" * 64,
    "implementationArtifactRef": "art:model.py", "sourceAnchorRefs": ["anc:spec-1"],
    "inputContract": {}, "outputContract": {}, "stateContract": {},
    "independenceNotes": {"sharesRtl": False},
    "instance": "u_dut", "snapshotId": "S1", "profileId": "P1", "source": "manual", "approvalState": "approved",
}
POLICY = {
    "identityScope": "per-id", "matchingRule": "key+epoch", "orderingRule": {"sameId": "ordered", "crossId": "free"},
    "fieldRules": [{"fieldRef": "data", "metric": "exact"},
                   {"fieldRef": "v", "metric": "abs", "limit": 0, "zeroReferencePolicy": "x"}],
    "timeoutRule": {"deadline": 10}, "resetRule": "flush",
}
TXN = {"key": "k1", "epoch": 0, "acceptOrder": 0, "expectedFields": {"data": 1}, "sourceRefs": ["anc:spec-1"]}
RESULT = {"expectedRef": "k1@0", "actualRef": "a1", "classification": "matched",
          "fieldMismatches": [], "timeEvidence": {}}


def doc(**kw):
    base = {"version": "candidate-0.23", "referenceModels": [MODEL], "comparisonPolicies": [POLICY],
            "expectedTransactions": [TXN], "matchResults": [RESULT]}
    base.update(kw)
    return copy.deepcopy(base)


def result(**kw):
    return doc(matchResults=[dict(RESULT, **kw)])


class ReferenceScoreboardTest(unittest.TestCase):
    def test_valid_document(self):
        self.assertEqual(check_reference_scoreboard(doc()), [])

    def test_missing_required_field_in_each_type(self):
        for key, item in (("referenceModels", MODEL), ("comparisonPolicies", POLICY),
                          ("expectedTransactions", TXN), ("matchResults", RESULT)):
            for field in item:
                if key == "matchResults" and field in ("expectedRef", "actualRef"):
                    continue
                broken = {k: v for k, v in item.items() if k != field}
                self.assertTrue(check_reference_scoreboard(doc(**{key: [broken]})), (key, field))

    def test_field_rule_requires_fieldref_and_metric_only(self):
        for rule in ({"metric": "exact"}, {"fieldRef": "d"}, {"fieldRef": "d", "metric": "exact", "extra": 1}):
            bad = dict(POLICY, fieldRules=[rule])
            self.assertTrue(check_reference_scoreboard(doc(comparisonPolicies=[bad])))

    def test_boundaries_and_unknown_keys(self):
        self.assertTrue(check_reference_scoreboard(doc(expectedTransactions=[dict(TXN, epoch=-1)])))
        self.assertTrue(check_reference_scoreboard(doc(expectedTransactions=[dict(TXN, acceptOrder=1.5)])))
        self.assertTrue(check_reference_scoreboard(doc(referenceModels=[dict(MODEL, versionDigest="abc")])))
        self.assertTrue(check_reference_scoreboard(doc(referenceModels=[dict(MODEL, guess=1)])))
        self.assertTrue(check_reference_scoreboard(doc(version="0.22")))

    def test_duplicates(self):
        self.assertTrue(check_reference_scoreboard(doc(referenceModels=[MODEL, MODEL])))
        self.assertTrue(check_reference_scoreboard(doc(expectedTransactions=[TXN, TXN])))
        self.assertEqual(check_reference_scoreboard(doc(expectedTransactions=[TXN, dict(TXN, epoch=1)])), [])
        dup = dict(POLICY, fieldRules=[POLICY["fieldRules"][0]] * 2)
        self.assertTrue(check_reference_scoreboard(doc(comparisonPolicies=[dup])))

    def test_same_key_epoch_with_distinct_accept_order_is_allowed(self):
        self.assertEqual(check_reference_scoreboard(doc(expectedTransactions=[TXN, dict(TXN, acceptOrder=1)])), [])

    def test_ulp_rule_needs_declared_float64_format(self):
        ulp = {"fieldRef": "data", "metric": "ulp", "limit": 1, "format": "float64"}
        self.assertEqual(check_reference_scoreboard(doc(comparisonPolicies=[dict(POLICY, fieldRules=[ulp])])), [])
        bad = dict(ulp, format="float32")
        self.assertTrue(check_reference_scoreboard(doc(comparisonPolicies=[dict(POLICY, fieldRules=[bad])])))
        board = sb.Scoreboard(sb.to_runtime_policy(dict(POLICY, fieldRules=[ulp])))
        board.accept("k1", {"data": 1.0}, "spec")
        board.respond("k1", {"data": 1.0 + 2.0 ** -52})
        board.accept("k1", {"data": 1.0}, "spec")
        board.respond("k1", {"data": 1.0 + 2.0 ** -50})
        self.assertEqual([r["classification"] for r in board.results], ["match", "value_mismatch"])

    def test_unsupported_identity_or_matching_is_unknown(self):
        rules = [{"fieldRef": "data", "metric": "exact"}]
        supported = dict(POLICY, fieldRules=rules)
        unsupported = dict(supported, identityScope="zzz", matchingRule="zzz")
        for policy, expected in ((supported, "match"), (unsupported, "unknown")):
            board = sb.Scoreboard(sb.to_runtime_policy(policy))
            board.accept("k1", {"data": 1}, "spec")
            self.assertEqual(board.respond("k1", {"data": 1}, ref="a1")["classification"], expected)

    def test_classification_ref_rules(self):
        only_expected = {k: v for k, v in RESULT.items() if k != "actualRef"}
        only_actual = {k: v for k, v in RESULT.items() if k != "expectedRef"}
        for cls, item, ok in (("extra", only_actual, True), ("extra", RESULT, False),
                              ("unmatched", only_expected, True), ("unmatched", RESULT, False),
                              ("duplicate", only_actual, True), ("matched", only_expected, False)):
            errors = check_reference_scoreboard(doc(matchResults=[dict(item, classification=cls)]))
            self.assertEqual(errors == [], ok, (cls, errors))

    def test_unknown_needs_no_refs_and_is_not_coerced(self):
        item = {"classification": "unknown", "fieldMismatches": [], "timeEvidence": {}}
        self.assertEqual(check_reference_scoreboard(doc(matchResults=[item])), [])
        self.assertTrue(check_reference_scoreboard(result(classification="guess")))

    def test_missing_requires_time_evidence(self):
        only_expected = {k: v for k, v in RESULT.items() if k != "actualRef"}
        self.assertTrue(check_reference_scoreboard(doc(matchResults=[dict(only_expected, classification="missing")])))
        confirmed = dict(only_expected, classification="missing", timeEvidence={"basis": "timeout", "time": 100})
        self.assertEqual(check_reference_scoreboard(doc(matchResults=[confirmed])), [])

    def test_wrong_value_requires_mismatches(self):
        self.assertTrue(check_reference_scoreboard(result(classification="wrong-value")))
        item = result(classification="wrong-value", fieldMismatches=[{"fieldRef": "data"}])
        self.assertEqual(check_reference_scoreboard(item), [])

    def test_runtime_result_is_candidate_match_result(self):
        policy = dict(POLICY, fieldRules=[{"fieldRef": "data", "metric": "exact"}])
        board = sb.Scoreboard(sb.to_runtime_policy(policy))
        board.accept("k1", {"data": 1}, "spec", source_refs=["anc:spec-1"])
        board.respond("k1", {"data": 2}, ref="a1")
        txn = dict(key="k1", epoch=0, acceptOrder=1, expectedFields={"data": 1}, sourceRefs=["anc:spec-1"])
        doc_ = doc(comparisonPolicies=[policy], expectedTransactions=[txn],
                   matchResults=[sb.to_match_result(board.results[0])])
        self.assertEqual(doc_["matchResults"][0]["classification"], "wrong-value")
        self.assertEqual(check_reference_scoreboard(doc_), [])
        self.assertEqual(check_reference_bindings(doc_, {"anc:spec-1"}, {"art:model.py"}, {"data"}), [])

    def test_runtime_policy_rejects_duplicate_field_ref(self):
        rule = {"fieldRef": "data", "metric": "exact"}
        with self.assertRaises(ValueError):
            sb.to_runtime_policy(dict(POLICY, fieldRules=[rule, rule]))

    def test_references_must_resolve(self):
        txn = dict(TXN, expectedFields={"data": 1})
        obj = doc(expectedTransactions=[txn], matchResults=[dict(RESULT, expectedRef="k1@0#0")])
        self.assertEqual(check_reference_bindings(obj, {"anc:spec-1"}, {"art:model.py"}, {"data", "v"}), [])
        errors = check_reference_bindings(obj, set(), set(), {"v"})
        self.assertEqual(len(errors), 4, errors)
        mismatch = doc(matchResults=[dict(RESULT, classification="wrong-value", fieldMismatches=[{"fieldRef": "zz"}])])
        self.assertTrue(check_reference_bindings(mismatch, {"anc:spec-1"}, {"art:model.py"}, {"data"}))
        unknown = doc(matchResults=[{"classification": "unknown", "fieldMismatches": [], "timeEvidence": {}}])
        self.assertEqual(check_reference_bindings(unknown, {"anc:spec-1"}, {"art:model.py"}, {"data", "v"}), [])

    def test_unknown_attributes_are_kept_and_reported(self):
        plain = preserve_unknown_attributes(doc())
        self.assertEqual((plain["status"], plain["unknownAttributes"]), ("checked", []))
        raw = preserve_unknown_attributes(doc(referenceModels=[dict(MODEL, vendorTag={"x": 1})]))
        self.assertEqual(raw["status"], "unknown")
        self.assertEqual(raw["unknownAttributes"], [dict(path="referenceModels/0", name="vendorTag", raw={"x": 1})])
        self.assertEqual(check_reference_scoreboard(raw["document"]), [])


if __name__ == "__main__":
    unittest.main()

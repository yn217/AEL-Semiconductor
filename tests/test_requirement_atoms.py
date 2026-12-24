from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from requirement_atoms import (check_equivalence, check_group, filter_findings, mark_stale,
                               merge_redecomposition, validate_draft)

S = lambda n: dict(symbol=n)
NOT = lambda a: dict(op="not", arg=a)
AND = lambda *a: dict(op="and", args=list(a))
OR = lambda *a: dict(op="or", args=list(a))

SOURCE = "Write受理時はWrite Pointerを更新する。ただし最終アドレスの場合は先頭に戻る。"


def draft(i, quote, **kw):
    d = dict(draftId=i, groupId="G1", scope=dict(ip="FIFO", profile="default"),
             sourceEvidence=[dict(occurrenceId="OCC-1", locatorRef="LOC-1", quote=quote)],
             trigger=dict(event="write_accept"), guard=None,
             effect=dict(kind="update", target="write_pointer", value=None),
             timing=dict(clock=None, minCycles=None, maxCycles=None), classification="EXPLICIT",
             unresolvedFields=["effect.value", "timing.clock", "timing.minCycles", "timing.maxCycles"],
             reviewState="PENDING")
    d.update(kw)
    return d


class DraftTest(unittest.TestCase):
    def test_valid_draft_keeps_null_as_unresolved(self):
        self.assertEqual(validate_draft(draft("A", "q")), [])

    def test_null_must_be_declared_and_zero_is_a_value(self):
        d = draft("A", "q", unresolvedFields=[])
        codes = {f["field"] for f in validate_draft(d) if f["code"] == "NULL_NOT_DECLARED_UNRESOLVED"}
        self.assertEqual(codes, {"effect.value", "timing.clock", "timing.minCycles", "timing.maxCycles"})
        d = draft("A", "q", timing=dict(clock="clk", minCycles=0, maxCycles=None),
                  unresolvedFields=["effect.value", "timing.maxCycles"])
        self.assertEqual(validate_draft(d), [])
        d["unresolvedFields"].append("timing.minCycles")
        self.assertEqual([f["code"] for f in validate_draft(d)], ["RESOLVED_FIELD_LISTED"])

    def test_missing_evidence_and_bad_enums(self):
        codes = [f["code"] for f in validate_draft(draft("A", "q", sourceEvidence=[], classification="X", reviewState="Y"))]
        self.assertEqual(sorted(codes), ["BAD_CLASSIFICATION", "BAD_REVIEW_STATE", "NO_EVIDENCE"])
        self.assertEqual(validate_draft(draft("A", ""))[0]["code"], "BAD_EVIDENCE")

    def test_approval_with_unresolved_fields_is_flagged(self):
        codes = [f["code"] for f in validate_draft(draft("A", "q", reviewState="APPROVED"))]
        self.assertIn("APPROVED_WITH_UNRESOLVED", codes)


class EquivalenceTest(unittest.TestCase):
    ORIGINAL = [dict(condition=AND(OR(S("A"), S("B")), NOT(S("C"))), effect="X")]

    def test_or_split_keeps_not_c(self):
        split = [dict(condition=AND(S("A"), NOT(S("C"))), effect="X"),
                 dict(condition=AND(S("B"), NOT(S("C"))), effect="X")]
        self.assertEqual(check_equivalence(self.ORIGINAL, split)["result"], "EQUIVALENT")

    def test_or_to_and_is_not_equivalent_with_counterexample(self):
        wrong = [dict(condition=AND(S("A"), S("B"), NOT(S("C"))), effect="X")]
        r = check_equivalence(self.ORIGINAL, wrong)
        self.assertEqual(r["result"], "NOT_EQUIVALENT")
        self.assertNotEqual(r["original"], r["decomposed"])

    def test_dropped_not_c_detected(self):
        dropped = [dict(condition=S("A"), effect="X"), dict(condition=S("B"), effect="X")]
        self.assertEqual(check_equivalence(self.ORIGINAL, dropped)["result"], "NOT_EQUIVALENT")

    def test_fabricated_converse_detected(self):
        orig = [dict(condition=S("A"), effect="X")]
        conv = orig + [dict(condition=NOT(S("A")), effect="NOT_X")]
        self.assertEqual(check_equivalence(orig, conv)["result"], "NOT_EQUIVALENT")

    def test_contradictory_assumptions_are_vacuous_not_proved(self):
        r = check_equivalence(self.ORIGINAL, [], assumptions=AND(S("A"), NOT(S("A"))))
        self.assertEqual(r["result"], "VACUOUS")

    def test_symbol_budget_gives_unknown(self):
        big = [dict(condition=AND(*[S("s%d" % i) for i in range(20)]), effect="X")]
        self.assertEqual(check_equivalence(big, big)["result"], "UNKNOWN")


class GroupTest(unittest.TestCase):
    def group(self, **kw):
        g = dict(groupId="G1", source=dict(text=SOURCE, start=100), children=["B", "C"],
                 relations=[dict(id="R1", kind="exception", members=["B", "C"])])
        g.update(kw)
        return g

    def drafts(self):
        return [draft("B", "Write受理時はWrite Pointerを更新する。", guard=NOT(S("last_address"))),
                draft("C", "ただし最終アドレスの場合は先頭に戻る。", guard=S("last_address"),
                      effect=dict(kind="reset_to_first", target="write_pointer", value=None))]

    def codes(self, findings):
        return sorted(f["code"] for f in findings)

    def test_clean_group(self):
        self.assertEqual(check_group(self.group(), self.drafts()), [])

    def test_unmapped_source_range_reported_with_offsets(self):
        findings = check_group(self.group(), self.drafts()[:1])
        self.assertIn("DANGLING_CHILD", self.codes(findings))
        unmapped = [f for f in findings if f["code"] == "UNMAPPED_SOURCE"][0]
        self.assertEqual(SOURCE[unmapped["startChar"] - 100:unmapped["endChar"] - 100], "ただし最終アドレスの場合は先頭に戻る。")

    def test_no_evidence_and_foreign_quote(self):
        d = self.drafts()
        d[0]["sourceEvidence"] = []
        d[1]["sourceEvidence"][0]["quote"] = "存在しない文"
        codes = self.codes(check_group(self.group(), d))
        self.assertIn("NO_EVIDENCE", codes)
        self.assertIn("QUOTE_NOT_IN_SOURCE", codes)
        self.assertEqual(len(filter_findings(check_group(self.group(), d), "no_evidence")), 2)

    def test_duplicate_obligation(self):
        d = self.drafts()
        d[1] = dict(d[0], draftId="C")
        findings = check_group(self.group(), d)
        self.assertEqual(filter_findings(findings, "over_decomposed")[0]["of"], "B")

    def test_lost_simultaneity_relation(self):
        g = self.group(relations=[], requiredRelations=["simultaneous"])
        self.assertEqual(filter_findings(check_group(g, self.drafts()), "under_decomposed")[0]["kind"], "simultaneous")
        g = self.group(relations=[dict(id="R", kind="simultaneous", members=["B", "Z"])])
        self.assertIn("RELATION_MEMBER_MISSING", self.codes(check_group(g, self.drafts())))

    def test_semantic_result_is_reported_when_obligations_given(self):
        g = self.group(originalObligations=[dict(condition=OR(S("A"), S("B")), effect="X")],
                       decomposedObligations=[dict(condition=AND(S("A"), S("B")), effect="X")])
        findings = check_group(g, self.drafts())
        self.assertEqual(len(filter_findings(findings, "meaning_change")), 1)


class LifecycleTest(unittest.TestCase):
    def test_changed_source_marks_stale_without_mutating(self):
        d = draft("A", "q", inputDigest="old", reviewState="APPROVED")
        out = mark_stale([d], dict(G1="new"))
        self.assertEqual(out[0]["reviewState"], "STALE")
        self.assertEqual(out[0]["staleFromState"], "APPROVED")
        self.assertEqual(d["reviewState"], "APPROVED")
        self.assertEqual(mark_stale([d], dict(G1="old"))[0]["reviewState"], "APPROVED")

    def test_redecomposition_never_overwrites_approval(self):
        old = [draft("A", "q", reviewState="APPROVED")]
        changed = draft("A", "q", classification="INFERRED")
        merged = merge_redecomposition(old, [changed, draft("N", "q")])
        self.assertEqual(merged[0]["reviewState"], "APPROVED")
        self.assertEqual(merged[0]["classification"], "EXPLICIT")
        rev = [m for m in merged if m.get("supersedes") == "A"][0]
        self.assertEqual((rev["draftId"], rev["reviewState"]), ("A#rev1", "PENDING"))
        self.assertEqual([m["reviewState"] for m in merged if m["draftId"] == "N"], ["PENDING"])


if __name__ == "__main__":
    unittest.main()

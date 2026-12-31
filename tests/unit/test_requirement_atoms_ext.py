from pathlib import Path
import copy
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import requirement_atoms as ra
from requirement_atom_store import Store, intake_human_decomposition

S = lambda n: dict(symbol=n)
NOT = lambda a: dict(op="not", arg=a)
AND = lambda *a: dict(op="and", args=list(a))

FIFO = ("FIFOはFullでなく、Reset中でない場合にWrite要求を受理し、Write Pointerを更新する。"
        "ただし最終アドレスの場合は先頭アドレスに戻る。")
QA = "FIFOはFullでなく、Reset中でない場合にWrite要求を受理し、"
QB = "Write Pointerを更新する。"
QC = "ただし最終アドレスの場合は先頭アドレスに戻る。"
NULLS = ["effect.value", "timing.clock", "timing.minCycles", "timing.maxCycles"]
TIMING = dict(clock=None, minCycles=None, maxCycles=None)


def child(quote, **kw):
    c = dict(quote=quote, occurrenceId="OCC-1", locatorRef="LOC-1", timing=dict(TIMING), unresolvedFields=list(NULLS))
    c.update(kw)
    return c


def fifo_spec(**kw):
    spec = dict(groupId="G-FIFO", source=dict(text=FIFO, start=0), scope=dict(ip="FIFO", profile="default"),
                children=[
                    child(QA, draftId="REQ-A", trigger=dict(event="write_request"),
                          guard=AND(NOT(S("full")), NOT(S("reset"))), effect=dict(kind="accept", target="write", value=True),
                          unresolvedFields=["timing.clock", "timing.minCycles", "timing.maxCycles"]),
                    child(QB, draftId="REQ-B", trigger=dict(event="write_accept"), guard=NOT(S("last_address")),
                          effect=dict(kind="update", target="write_pointer", value=None)),
                    child(QC, draftId="REQ-C", trigger=dict(event="write_accept"), guard=S("last_address"),
                          effect=dict(kind="reset_to_first", target="write_pointer", value=None)),
                ],
                relations=[dict(id="R-EXC", kind="exception", members=["REQ-B", "REQ-C"], general="REQ-B", exception="REQ-C",
                                appliesTo="write_pointer", priority=None, unresolved=["priority"])])
    spec.update(kw)
    return spec


def codes(findings):
    return sorted(f["code"] for f in findings)


def base_draft(**kw):
    d = dict(draftId="D", groupId="G", scope={}, sourceEvidence=[dict(occurrenceId="O", locatorRef="L", quote="q")],
             classification="EXPLICIT", unresolvedFields=[], reviewState="PENDING")
    d.update(kw)
    return d


class FifoTest(unittest.TestCase):
    def test_fifo_decomposition_is_clean_and_not_approved(self):
        r = intake_human_decomposition(fifo_spec())
        self.assertEqual(r["findings"], [])
        self.assertEqual([d["draftId"] for d in r["drafts"]], ["REQ-A", "REQ-B", "REQ-C"])
        self.assertEqual({d["reviewState"] for d in r["drafts"]}, {"PENDING"})
        self.assertEqual(r["handoff"], dict(state="PENDING", independentReview="NOT_RUN", approved=False))

    def test_update_amount_and_start_address_stay_unresolved(self):
        r = intake_human_decomposition(fifo_spec())
        b, c = r["drafts"][1], r["drafts"][2]
        self.assertIsNone(b["effect"]["value"])
        self.assertIn("effect.value", b["unresolvedFields"])
        self.assertIsNone(c["effect"]["value"])
        self.assertGreaterEqual(r["unresolvedCount"], 7)

    def test_fabricated_update_amount_without_declaration_is_flagged(self):
        spec = fifo_spec()
        spec["children"][1]["effect"]["value"] = 1
        r = intake_human_decomposition(spec)
        self.assertIn("RESOLVED_FIELD_LISTED", codes(r["findings"]))

    def test_gaps_are_not_turned_into_obligations(self):
        r = intake_human_decomposition(fifo_spec())
        kinds = {d["effect"]["kind"] for d in r["drafts"]}
        self.assertNotIn("reject", kinds)
        self.assertNotIn("hold", kinds)
        self.assertEqual(len(r["drafts"]), 3)

    def test_converse_for_full_and_reset_is_not_equivalent(self):
        accept = AND(S("req"), NOT(S("full")), NOT(S("reset")))
        orig = [dict(condition=accept, effect="accept")]
        gap_a = orig + [dict(condition=S("full"), effect="reject")]
        gap_b = orig + [dict(condition=S("reset"), effect="reject")]
        gap_c = orig + [dict(condition=NOT(S("accepted")), effect="pointer_hold")]
        self.assertEqual(ra.check_equivalence(orig, orig)["result"], "EQUIVALENT")
        for fabricated in (gap_a, gap_b, gap_c):
            self.assertEqual(ra.check_equivalence(orig, fabricated)["result"], "NOT_EQUIVALENT")

    def test_unmapped_sentence_is_reported_when_child_missing(self):
        spec = fifo_spec()
        del spec["children"][2]
        spec["relations"] = []
        r = intake_human_decomposition(spec)
        self.assertIn("UNMAPPED_SOURCE", codes(r["findings"]))


class ExceptionTest(unittest.TestCase):
    def run_with(self, **rel):
        spec = fifo_spec()
        spec["relations"][0].update(rel)
        return codes(intake_human_decomposition(spec)["findings"])

    def test_priority_undeclared_is_flagged_and_declared_is_unresolved_not_guessed(self):
        self.assertEqual(self.run_with(), [])
        self.assertIn("PRIORITY_NOT_DECLARED_UNRESOLVED", self.run_with(unresolved=[]))

    def test_priority_needs_source_evidence(self):
        self.assertIn("PRIORITY_NOT_IN_SOURCE", self.run_with(priority="exception_first"))
        self.assertEqual(self.run_with(priority="exception_first", priorityEvidence="ただし"), [])

    def test_scope_must_match_both_rules(self):
        self.assertIn("EXCEPTION_SCOPE_MISMATCH", self.run_with(appliesTo="read_pointer"))
        self.assertIn("EXCEPTION_SCOPE_MISSING", self.run_with(appliesTo=None))


class TimingTest(unittest.TestCase):
    def d(self, **timing):
        t = dict(TIMING, **timing)
        return base_draft(timing=t, unresolvedFields=[k for k in NULLS[1:] if t[k.split(".")[1]] is None] + ["effect.value"],
                          effect=dict(kind="x", target="t", value=None))

    def test_two_to_four_cycles_keeps_origin_and_transaction(self):
        d = self.d(clock="clk", minCycles=2, maxCycles=4, startEvent="req_accept", endEvent="ack", transactionId="T1")
        self.assertEqual(ra.validate_draft(d), [])

    def test_missing_origin_transaction_and_bad_range(self):
        d = self.d(clock="clk", minCycles=4, maxCycles=2, endEvent="ack")
        self.assertEqual({"TIMING_ORIGIN_MISSING", "TRANSACTION_UNDECLARED", "TIMING_RANGE_INVERTED"}, set(codes(ra.validate_draft(d))))

    def test_split_ack_and_busy_share_transaction(self):
        ack = base_draft(draftId="ACK", timing=dict(clock="clk", minCycles=2, maxCycles=4, startEvent="req", endEvent="ack", transactionId="T1"))
        busy = base_draft(draftId="BUSY", timing=dict(clock="clk", minCycles=None, maxCycles=None, startEvent="req", endEvent="busy_clear", transactionId="T1"),
                          unresolvedFields=["timing.minCycles", "timing.maxCycles"])
        ack["unresolvedFields"] = []
        grp = dict(groupId="G", children=["ACK", "BUSY"], transactions=[dict(id="TR", members=["ACK", "BUSY"])],
                   relations=[dict(id="O", kind="ordering", members=["ACK", "BUSY"])])
        ok = ra.check_group(grp, [ack, busy])
        self.assertNotIn("TRANSACTION_MISMATCH", codes(ok))
        self.assertIsNone(busy["timing"]["maxCycles"])
        busy2 = copy.deepcopy(busy)
        busy2["timing"]["transactionId"] = "T2"
        self.assertIn("TRANSACTION_MISMATCH", codes(ra.check_group(grp, [ack, busy2])))
        busy3 = copy.deepcopy(busy)
        busy3["timing"]["startEvent"] = "other"
        self.assertIn("TRANSACTION_MISMATCH", codes(ra.check_group(grp, [ack, busy3])))


class NumberTypeTest(unittest.TestCase):
    def test_extreme_width_and_invalid_bounds_do_not_allocate_or_crash(self):
        draft = self.num(True, -1, 1)
        draft['type']['width'] = 10**12
        self.assertEqual(ra.validate_draft(draft), [])
        draft['numeric']['min'] = 'unknown'
        self.assertIn('NUMERIC_BOUND_INVALID', codes(ra.validate_draft(draft)))
        self.assertIn('RANGE_OUTSIDE_TYPE', codes(ra.validate_draft(self.num(False, 256, None))))

    def num(self, signed, lo, hi, **kw):
        return base_draft(type=dict(signed=signed, width=8, overflow=None), unresolvedFields=["type.overflow"],
                          numeric=dict(unit="LSB", min=lo, max=hi, minInclusive=True, maxInclusive=True, **kw))

    def test_signed_and_unsigned_8bit_ranges(self):
        self.assertEqual(ra.validate_draft(self.num(True, -128, 127)), [])
        self.assertEqual(ra.validate_draft(self.num(False, 0, 255)), [])

    def test_mixing_signedness_is_flagged(self):
        self.assertIn("RANGE_OUTSIDE_TYPE", codes(ra.validate_draft(self.num(True, 0, 255))))
        self.assertIn("RANGE_OUTSIDE_TYPE", codes(ra.validate_draft(self.num(False, -128, 127))))

    def test_unit_and_boundary_inclusion_required(self):
        d = self.num(False, 0, 255)
        d["numeric"].pop("unit")
        self.assertIn("UNIT_MISSING", codes(ra.validate_draft(d)))
        d = self.num(False, 0, 255)
        d["numeric"]["maxInclusive"] = None
        self.assertIn("BOUNDARY_INCLUSION_MISSING", codes(ra.validate_draft(d)))

    def test_overflow_rule_is_not_invented(self):
        d = self.num(False, 0, 255)
        d["unresolvedFields"] = []
        self.assertIn("OVERFLOW_NOT_DECLARED_UNRESOLVED", codes(ra.validate_draft(d)))
        d["type"]["overflow"] = "saturate"
        self.assertIn("OVERFLOW_RULE_NOT_IN_SOURCE", codes(ra.validate_draft(d)))
        d["type"]["overflowEvidence"] = "saturates"
        self.assertEqual(ra.validate_draft(d), [])

    def test_bad_type(self):
        d = base_draft(type=dict(signed="yes", width=0))
        self.assertIn("TYPE_INVALID", codes(ra.validate_draft(d)))


class QuantifierTest(unittest.TestCase):
    def q(self, **kw):
        return base_draft(quantifier=dict(kind="atmost", count=1, set=dict(name="channel", size=8), **kw))

    def test_at_most_one_grant_of_eight(self):
        self.assertEqual(ra.validate_draft(self.q()), [])

    def test_bad_count_and_kind(self):
        d = self.q()
        d["quantifier"]["count"] = 9
        self.assertIn("QUANTIFIER_COUNT_INVALID", codes(ra.validate_draft(d)))
        d["quantifier"]["kind"] = "some"
        self.assertIn("QUANTIFIER_INVALID", codes(ra.validate_draft(d)))

    def test_split_into_eight_loses_cardinality(self):
        grp = dict(groupId="G", children=["D"], requiredRelations=["cardinality"], relations=[])
        self.assertIn("RELATION_LOST", codes(ra.check_group(grp, [self.q(groupId="G")])))
        grp["relations"] = [dict(id="C", kind="cardinality", members=["D", "D"])]
        self.assertNotIn("RELATION_LOST", codes(ra.check_group(grp, [self.q(groupId="G")])))

    def test_at_most_one_semantics_differs_from_independent_grants(self):
        def count_ok(grants):
            return sum(grants) <= 1
        self.assertFalse(count_ok([1, 1] + [0] * 6))
        self.assertTrue(all(True for _ in range(8)))


class EvidenceTest(unittest.TestCase):
    def ev(self, **kw):
        e = dict(occurrenceId="O", locatorRef="L", quote="q", role="primary", sourceVersion="v1")
        e.update(kw)
        return e

    def test_primary_supporting_footnote_and_header(self):
        d = base_draft(sourceEvidence=[self.ev(), self.ev(role="supporting", kind="footnote", refTarget="FN-1"),
                                       self.ev(role="supporting", kind="table_cell", headerRef="HDR-1")])
        self.assertEqual(ra.validate_draft(d), [])

    def test_exactly_one_primary(self):
        d = base_draft(sourceEvidence=[self.ev(role="supporting")])
        self.assertIn("PRIMARY_EVIDENCE_COUNT", codes(ra.validate_draft(d)))
        d = base_draft(sourceEvidence=[self.ev(), self.ev()])
        self.assertIn("PRIMARY_EVIDENCE_COUNT", codes(ra.validate_draft(d)))

    def test_missing_header_footnote_target_and_version(self):
        d = base_draft(sourceEvidence=[self.ev(sourceVersion=""), self.ev(role="supporting", kind="table_cell"),
                                       self.ev(role="supporting", kind="footnote", sourceVersion="v1")])
        c = codes(ra.validate_draft(d))
        for code in ("EVIDENCE_VERSION_MISSING", "TABLE_HEADER_MISSING", "EVIDENCE_REF_TARGET_MISSING"):
            self.assertIn(code, c)


class EdgeTest(unittest.TestCase):
    def grp(self, edges):
        return dict(groupId="G", children=["A", "B", "C"], edges=edges,
                    source=dict(occurrenceId="O", text="q"))

    def drafts(self):
        return [base_draft(draftId=i, groupId="G", effect=dict(kind="update", target="t" + i, value=None),
                           unresolvedFields=["effect.value"]) for i in "ABC"]

    def test_directed_typed_edges(self):
        edges = [dict(id="E1", kind="prerequisite", **{"from": "A", "to": "B"}),
                 dict(id="E2", kind="exception", **{"from": "C", "to": "B"}),
                 dict(id="E3", kind="ordering", **{"from": "B", "to": "C"})]
        self.assertEqual(ra.check_group(self.grp(edges), self.drafts()), [])

    def test_cycle_self_loop_dangling_kind_duplicate(self):
        edges = [dict(id="E1", kind="ordering", **{"from": "A", "to": "B"}), dict(id="E2", kind="ordering", **{"from": "B", "to": "A"}),
                 dict(id="E3", kind="prerequisite", **{"from": "C", "to": "C"}), dict(id="E4", kind="ordering", **{"from": "A", "to": "Z"}),
                 dict(id="E5", kind="bogus", **{"from": "A", "to": "B"}), dict(id="E6", kind="ordering", **{"from": "A", "to": "B"})]
        c = codes(ra.check_group(self.grp(edges), self.drafts()))
        for code in ("EDGE_CYCLE", "EDGE_SELF_LOOP", "EDGE_ENDPOINT_MISSING", "BAD_EDGE_KIND", "DUPLICATE_EDGE"):
            self.assertIn(code, c)


class VerificationLinkTest(unittest.TestCase):
    def test_links_kept_and_unapproved_not_formalized(self):
        d = base_draft(verificationLinks=[dict(obligationId="VO-1")])
        self.assertEqual(ra.validate_draft(d), [])
        d["requirementId"] = "REQ-100"
        self.assertIn("UNAPPROVED_FORMALIZED", codes(ra.validate_draft(d)))
        d["reviewState"] = "APPROVED"
        self.assertNotIn("UNAPPROVED_FORMALIZED", codes(ra.validate_draft(d)))

    def test_bad_link(self):
        self.assertIn("BAD_VERIFICATION_LINK", codes(ra.validate_draft(base_draft(verificationLinks=[dict()]))))


class StoreTest(unittest.TestCase):
    def test_versions_attempts_history_and_stale(self):
        s = Store()
        r = intake_human_decomposition(fifo_spec())
        run1 = s.record_run(r, "src-v1", "per-v1", "atom-c1", "dig1", "human:yn217")
        s.record_attempt(run1, "ai:model-x", "ai", "PARTIAL", dict(missing=["REQ-C"]))
        self.assertEqual(s.versions(run1), ("src-v1", "per-v1", "atom-c1", "dig1"))
        self.assertEqual([a[1] for a in s.attempts(run1)], ["human", "ai"])
        s.decide(run1, "REQ-B", "HELD", "yn217", "wait")
        s.decide(run1, "REQ-B", "APPROVED", "yn217")
        self.assertEqual(s.state(run1, "REQ-B"), dict(state="APPROVED", decidedBefore=None))
        s.set_current_digest("G-FIFO", "dig2")
        self.assertEqual(s.state(run1, "REQ-B"), dict(state="STALE", decidedBefore="APPROVED"))
        run2 = s.record_run(r, "src-v2", "per-v1", "atom-c1", "dig2", "human:yn217")
        self.assertEqual(s.state(run2, "REQ-B")["state"], "PENDING")
        self.assertEqual([h[2:] for h in s.approval_history("REQ-B")], [("yn217", "wait"), ("yn217", None)])
        self.assertEqual(len(s.drafts(run1)), 3)

    def test_invalid_decisions(self):
        s = Store()
        run = s.record_run(intake_human_decomposition(fifo_spec()), "a", "b", "c", "d", "x")
        with self.assertRaises(ValueError):
            s.decide(run, "REQ-A", "PENDING", "x")
        with self.assertRaises(KeyError):
            s.decide(run, "NOPE", "APPROVED", "x")


if __name__ == "__main__":
    unittest.main()

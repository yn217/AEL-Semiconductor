"""#369: docs/50 acceptance (50-AT-01..05, ADDR-D01..D05) on isolated in-memory fixtures.

Expected values come from a brute-force byte-set oracle written from docs/50 section 9.2 (half-open
[base, base+size), adjacent = no overlap, overflow vs 2^addressBits), not from address_space itself.
AT-04 (GUI source/RTL/pattern navigation) is marked expectedFailure until it is implemented: the Region
schema has no decode/error-spec anchor fields, so the reverse path cannot be built yet. Nothing else is skipped.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import address_space as A

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part2.json"
RW = {"read": True, "write": True, "execute": False}


def space(**kw):
    return dict({"addressBits": 16, "unit": "byte"}, **kw)


def reg(i, base, size, **kw):
    return dict({"id": i, "base": base, "size": size, "permissions": RW, "priority": 1,
                 "decodeCondition": "always"}, **kw)


def oracle_bytes(base, size):
    return set(range(base, base + size))


def oracle_overlap(a, b):
    return sorted(oracle_bytes(*a) & oracle_bytes(*b))


class ContractIds(unittest.TestCase):
    def test_contract_lists_every_addr_id_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertEqual(cases[f"ADDR-D0{n}"]["status"], "not_run")


class AddrD01(unittest.TestCase):
    def test_adjacent_half_open_ranges_do_not_overlap(self):
        self.assertEqual(oracle_overlap((0x1000, 0x100), (0x1100, 0x100)), [])
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x100), reg("b", 0x1100, 0x100)])
        self.assertEqual((r["status"], r["overlaps"]), ("ok", []))

    def test_fault_one_byte_of_overlap_is_found_with_evidence(self):
        self.assertEqual(oracle_overlap((0x1000, 0x101), (0x1100, 0x100)), [0x1100])
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x101), reg("b", 0x1100, 0x100)])
        self.assertEqual(r["status"], "violation")
        o = r["overlaps"][0]
        self.assertEqual((o["a"], o["b"], o["start"], o["end"]), ("a", "b", 0x1100, 0x1101))


class AddrD02(unittest.TestCase):
    def test_partial_overlap_range_matches_oracle(self):
        want = oracle_overlap((0x1000, 0x100), (0x1080, 0x100))
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x100), reg("b", 0x1080, 0x100)])
        o = r["overlaps"][0]
        self.assertEqual((o["start"], o["end"]), (want[0], want[-1] + 1))
        self.assertEqual(o["end"] - o["start"], len(want))
        self.assertEqual((r["status"], o["class"]), ("violation", "unintended_overlap"))

    def test_fault_removing_the_overlap_clears_the_finding(self):
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x80), reg("b", 0x1080, 0x100)])
        self.assertEqual((r["status"], r["overlaps"]), ("ok", []))


class AddrD03(unittest.TestCase):
    def test_word_access_crossing_matches_byte_set_oracle(self):
        spec = dict(unit='word', wordBytes=4, addressBits=4, regions=[
            dict(id='A', base=0, size=2, permissions=['read'], decodeCondition='always'),
            dict(id='B', base=2, size=2, permissions=['read'], decodeCondition='always')])
        analysis = A.analyze_space(spec)
        for address, length in ((1, 4), (1, 5), (2, 4)):
            covered = set(range(address * 4, address * 4 + length))
            owners = [name for name, data in [('A', set(range(8))), ('B', set(range(8, 16)))] if covered & data]
            expected = 'crossing' if len(owners) > 1 else 'hit'
            self.assertEqual(A.check_access(analysis, dict(address=address, lengthBytes=length,
                                                          operation='read'))['result'], expected)

    regs = [reg("a", 0x1000, 0x100), reg("b", 0x1100, 0x100)]

    def test_two_byte_access_at_0x10ff_crosses_into_next_region(self):
        self.assertEqual({0x10FF, 0x1100} & oracle_bytes(0x1000, 0x100), {0x10FF})
        r = A.check_access(space(), self.regs, {"address": 0x10FF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["status"], "violation")
        ev = [e for e in r["events"] if e["kind"] == "crossing"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["regions"], ["a", "b"])

    def test_fault_one_byte_access_and_0x10fe_do_not_cross(self):
        for addr, n in ((0x10FF, 1), (0x10FE, 2)):
            r = A.check_access(space(), self.regs, {"address": addr, "lengthBytes": n, "operation": "read"})
            self.assertEqual((r["status"], r["regions"]), ("ok", ["a"]))

    def test_response_and_side_effect_are_not_invented(self):
        r = A.check_access(space(), self.regs, {"address": 0x10FF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual((r["events"][0]["response"], r["events"][0]["sideEffect"]), ("unknown", "unknown"))


class AddrD04(unittest.TestCase):
    tr = {"t": {"kind": "remap"}}

    def test_explicit_alias_is_separate_from_unintended_overlap(self):
        a = reg("a", 0x1000, 0x100, priority=2)
        alias = reg("b", 0x1000, 0x100, aliasRef="a", translationRef="t", anchor="spec#1")
        self.assertEqual(A.find_overlaps(space(), [a, alias], self.tr)["overlaps"][0]["class"], "explicit_alias")
        plain = reg("c", 0x1000, 0x100)
        r = A.find_overlaps(space(), [a, plain], self.tr)
        self.assertEqual((r["status"], r["overlaps"][0]["class"]), ("violation", "unintended_overlap"))

    def test_fault_alias_without_anchor_mode_or_priority_is_unknown_not_ok(self):
        a = reg("a", 0x1000, 0x100, priority=2)
        alias = reg("b", 0x1000, 0x100, aliasRef="a", translationRef="t", anchor="spec#1")
        for broken, tr in ((dict(alias, anchor=None), self.tr), (alias, {}), (dict(alias, priority=None), self.tr)):
            r = A.find_overlaps(space(), [a, broken], tr)
            self.assertEqual((r["status"], r["overlaps"][0]["class"]), ("unknown", "unknown"))

    def test_fault_equal_priority_alias_is_a_conflict(self):
        a = reg("a", 0x1000, 0x100)
        alias = reg("b", 0x1000, 0x100, aliasRef="a", translationRef="t", anchor="spec#1")
        self.assertEqual(A.find_overlaps(space(), [a, alias], self.tr)["overlaps"][0]["class"], "conflict")


class AddrD05(unittest.TestCase):
    def test_region_ending_exactly_at_2_pow_bits_is_legal(self):
        top = 1 << 16
        self.assertEqual(A.normalize_region(space(), reg("a", top - 0x100, 0x100))["status"], "ok")
        self.assertEqual(A.normalize_region(space(), reg("a", 0, top))["status"], "ok")

    def test_fault_one_byte_past_the_top_is_a_violation_at_any_width(self):
        self.assertEqual(A.normalize_region(space(), reg("a", (1 << 16) - 0x100, 0x101))["status"], "violation")
        n = A.normalize_region(space(addressBits=128), reg("a", (1 << 128) - 1, 2))
        self.assertEqual(n["status"], "violation")
        r = A.check_access(space(), [reg("a", 0, 1 << 16)], {"address": 0xFFFF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["status"], "violation")
        r = A.check_access(space(), [reg("a", 0, 1 << 16)], {"address": 0xFFFE, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["status"], "ok")


class At01(unittest.TestCase):
    def test_boundary_sweep_matches_oracle(self):
        base, size = 0x1000, 0x100
        regs = [reg("a", base, size)]
        for addr in (base - 1, base, base + size - 1, base + size):
            r = A.check_access(space(), regs, {"address": addr, "lengthBytes": 1, "operation": "read"})
            expect = "ok" if addr in oracle_bytes(base, size) else "violation"
            self.assertEqual(r["status"], expect, hex(addr))

    def test_exhaustive_small_pairs_agree_with_oracle(self):
        sp = space(addressBits=4)
        for b1 in range(0, 8):
            for s1 in range(1, 5):
                for b2 in range(0, 8):
                    for s2 in range(1, 5):
                        r = A.find_overlaps(sp, [reg("a", b1, s1), reg("b", b2, s2)])
                        want = oracle_overlap((b1, s1), (b2, s2))
                        got = r["overlaps"]
                        self.assertEqual(bool(got), bool(want), (b1, s1, b2, s2))
                        if want:
                            self.assertEqual((got[0]["start"], got[0]["end"]), (want[0], want[-1] + 1))


class At02(unittest.TestCase):
    def test_injected_faults_are_detected_with_a_reason(self):
        z = A.normalize_region(space(), reg("a", 0x10, 0))
        self.assertEqual(z["status"], "violation")
        self.assertTrue(z["reasons"])
        r = A.find_overlaps(space(), [reg("a", 0x10, 0), reg("b", 0x20, 4)])
        self.assertEqual(r["status"], "violation")
        self.assertEqual(r["regionIssues"][0]["id"], "a")

    def test_missing_permission_and_decode_miss_are_reported_separately(self):
        regs = [reg("a", 0x1000, 0x100, permissions={"read": True, "write": False})]
        miss = A.check_access(space(), regs, {"address": 0x2000, "lengthBytes": 1, "operation": "read"})
        deny = A.check_access(space(), regs, {"address": 0x1000, "lengthBytes": 1, "operation": "write"})
        self.assertEqual([e["kind"] for e in miss["events"]], ["decodeMiss"])
        self.assertEqual([e["kind"] for e in deny["events"]], ["permission"])
        ok = A.check_access(space(), regs, {"address": 0x1000, "lengthBytes": 1, "operation": "read"})
        self.assertEqual((ok["status"], ok["events"]), ("ok", []))

    def test_alias_with_evidence_reports_range_without_reason(self):
        a = reg("a", 0x1000, 0x100, priority=2)
        alias = reg("b", 0x1080, 0x100, aliasRef="a", translationRef="t", anchor="spec#1")
        o = A.analyze_space(dict(space(), regions=[a, alias], translations={"t": {"id": "t", "kind": "remap"}}))["overlaps"][0]
        self.assertEqual((o["start"], o["end"]), (0x1080, 0x1100))
        self.assertEqual((o["aliasVerdict"], o["aliasReasons"]), ("explicit_alias", []))

    def test_fault_alias_without_anchor_reports_range_and_reason(self):
        a = reg("a", 0x1000, 0x100, priority=2)
        alias = reg("b", 0x1080, 0x100, aliasRef="a", translationRef="t")
        o = A.analyze_space(dict(space(), regions=[a, alias], translations={"t": {"id": "t", "kind": "remap"}}))["overlaps"][0]
        self.assertEqual((o["start"], o["end"]), (0x1080, 0x1100))
        self.assertEqual(o["aliasVerdict"], "unknown")
        self.assertIn("alias evidence (anchor) missing", o["aliasReasons"])


class At03(unittest.TestCase):
    acc = {"address": 0x1000, "lengthBytes": 4, "operation": "read"}

    def test_undefined_inputs_are_unknown_and_not_violation_or_ok(self):
        for regs in ([reg("a", None, 4)], [reg("a", 0x1000, 0x100, permissions=None)]):
            self.assertEqual(A.check_access(space(), regs, self.acc)["status"], "unknown")
        self.assertEqual(A.normalize_region({"addressBits": 8}, reg("a", 0, 4))["status"], "unknown")

    def test_zero_base_is_a_defined_value_not_undefined(self):
        n = A.normalize_region(space(), reg("a", 0, 4))
        self.assertEqual((n["status"], n["start"], n["end"]), ("ok", 0, 4))
        self.assertEqual(A.normalize_region(space(), reg("a", None, 4))["status"], "unknown")

    def test_undefined_burst_sequence_is_unknown_while_defined_one_is_ok(self):
        regs = [reg("a", 0x1000, 0x100)]
        self.assertEqual(A.check_access(space(), regs, dict(self.acc, burstKind="wrap"))["status"], "unknown")
        self.assertEqual(A.check_access(space(), regs, dict(self.acc, burstKind="incr"))["status"], "ok")

    def test_not_applicable_permission_is_unknown_and_never_hit(self):
        regs = [reg("a", 0x1000, 0x100, permissions={"state": "notApplicable"})]
        r = A.check_access(A.analyze_space(space(regions=regs)), self.acc)
        self.assertEqual(r["result"], "unknown")
        self.assertIn("permissions notApplicable", r["reason"])

    def test_undetermined_and_not_applicable_burst_have_distinct_reasons(self):
        regs = [reg("a", 0x1000, 0x100)]
        analysis = A.analyze_space(space(regions=regs))
        unknown = A.check_access(analysis, dict(self.acc, burstKind="unknown"))
        not_applicable = A.check_access(analysis, dict(self.acc, burstKind="notApplicable"))
        self.assertEqual((unknown["result"], not_applicable["result"]), ("unknown", "unknown"))
        self.assertIn("undetermined", unknown["reason"])
        self.assertIn("notApplicable", not_applicable["reason"])

    def test_unevaluated_decode_condition_is_unknown(self):
        regs = [reg("a", 0x1000, 0x100, decodeCondition="mode==1")]
        self.assertEqual(A.check_access(space(), regs, self.acc)["status"], "unknown")


class At04(unittest.TestCase):
    @unittest.expectedFailure
    def test_gui_bidirectional_navigation_between_source_and_rtl_pattern(self):
        self.assertTrue(any(hasattr(A, n) for n in ("navigation_links", "build_links", "source_links")),
                        "NOT IMPLEMENTED: no address-space source<->RTL/pattern link model or browser view (docs/50 section 5, 9.4)")


class At05(unittest.TestCase):
    def test_old_evidence_is_not_current_pass_after_profile_or_snapshot_change(self):
        fn = getattr(A, "evaluate_evidence", None) or getattr(A, "mark_stale", None)
        self.assertIsNotNone(fn)
        old = {"snapshot": "s1", "profile": "p1", "status": "ok"}
        self.assertEqual(fn(old, "s1", "p1")["state"], "current")
        self.assertEqual(fn(old, "s2", "p1")["state"], "stale")
        self.assertEqual(fn(old, "s1", "p2")["state"], "stale")
        self.assertEqual(fn(old, None, "p1")["state"], "unknown")
        self.assertEqual(fn({"status": "ok"}, "s1", "p1")["state"], "unknown")

    def test_real_analysis_result_is_current_only_for_its_own_snapshot_and_profile(self):
        sp = space(regions=[reg("a", 0x1000, 0x100), reg("b", 0x1100, 0x100)])
        res = A.analyze_space(sp, "s1", "p1")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(A.evaluate_evidence(res, "s1", "p1")["state"], "current")
        for snap, prof, changed in (("s2", "p1", "snapshot"), ("s1", "p2", "profile")):
            r = A.evaluate_evidence(res, snap, prof)
            self.assertEqual(r["state"], "stale")
            self.assertIn(changed, r["reason"])
        both = A.evaluate_evidence(res, "s2", "p2")
        self.assertEqual(both["state"], "stale")
        self.assertIn("snapshot", both["reason"])
        self.assertIn("profile", both["reason"])
        unpinned = A.analyze_space(sp)
        self.assertEqual(A.evaluate_evidence(unpinned, "s1", "p1")["state"], "unknown")


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import address_space as A

RW = {"read": True, "write": True, "execute": False}


def space(**kw):
    s = {"addressBits": 32, "unit": "byte"}
    s.update(kw)
    return s


def reg(i, base, size, **kw):
    r = {"id": i, "base": base, "size": size, "permissions": RW, "priority": 1, "decodeCondition": "always"}
    r.update(kw)
    return r


class AddressSpaceTests(unittest.TestCase):
    def test_d01_adjacent_not_overlapping(self):
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x100), reg("b", 0x1100, 0x100)])
        self.assertEqual((r["status"], r["overlaps"]), ("ok", []))

    def test_d02_overlap_detected(self):
        r = A.find_overlaps(space(), [reg("a", 0x1000, 0x100), reg("b", 0x1080, 0x100)])
        self.assertEqual(r["status"], "violation")
        o = r["overlaps"][0]
        self.assertEqual((o["class"], o["start"], o["end"]), ("unintended_overlap", 0x1080, 0x1100))

    def test_d03_access_crosses_boundary(self):
        regs = [reg("a", 0x1000, 0x100), reg("b", 0x1100, 0x100, priority=2)]
        sp = space(errorSpec={"crossing": {"response": "SLVERR"}})
        r = A.check_access(sp, regs, {"address": 0x10FF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["status"], "violation")
        ev = r["events"][0]
        self.assertEqual((ev["kind"], ev["response"], ev["sideEffect"]),
                         ("crossing", "SLVERR", "unknown"))
        ok = A.check_access(sp, regs, {"address": 0x10FE, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(ok["status"], "ok")

    def test_d04_alias_vs_unintended(self):
        a = reg("a", 0x1000, 0x100, priority=2)
        b = reg("b", 0x1000, 0x100, aliasRef="a", translationRef="t", anchor="spec#1")
        tr = {"t": {"kind": "remap"}}
        r = A.find_overlaps(space(), [a, b], tr)
        self.assertEqual((r["status"], r["overlaps"][0]["class"]), ("ok", "explicit_alias"))
        r = A.find_overlaps(space(), [a, dict(b, anchor=None)], tr)
        self.assertEqual((r["status"], r["overlaps"][0]["class"]), ("unknown", "unknown"))
        self.assertEqual(A.find_overlaps(space(), [a, b])["status"], "unknown")
        r = A.find_overlaps(space(), [dict(a, priority=1), b], tr)
        self.assertEqual(r["overlaps"][0]["class"], "conflict")
        r = A.find_overlaps(space(), [a, reg("c", 0x1000, 0x10)], tr)
        self.assertEqual(r["overlaps"][0]["class"], "unintended_overlap")

    def test_d05_overflow(self):
        sp = space(addressBits=16)
        self.assertEqual(A.normalize_region(sp, reg("a", 0xFF00, 0x100))["status"], "ok")
        self.assertEqual(A.normalize_region(sp, reg("a", 0xFF00, 0x101))["status"], "violation")
        self.assertEqual(A.normalize_region(sp, reg("a", 0, 1 << 16))["status"], "ok")
        big = A.normalize_region(space(addressBits=64), reg("a", (1 << 64) - 1, 2))
        self.assertEqual(big["status"], "violation")
        r = A.check_access(sp, [reg("a", 0, 1 << 16)],
                           {"address": 0xFFFF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["status"], "violation")

    def test_size_and_undefined(self):
        self.assertEqual(A.normalize_region(space(), reg("a", 0, 0))["status"], "violation")
        self.assertEqual(A.normalize_region(space(), reg("a", 0, -1))["status"], "violation")
        self.assertEqual(A.normalize_region(space(), reg("a", None, 4))["status"], "unknown")
        self.assertEqual(A.normalize_region(space(), reg("a", True, 4))["status"], "unknown")
        self.assertEqual(A.normalize_region({"addressBits": 8}, reg("a", 0, 4))["status"], "unknown")
        self.assertEqual(A.normalize_region(space(unit="word"), reg("a", 0, 4))["status"], "unknown")

    def test_word_unit_normalized_to_bytes(self):
        sp = space(unit="word", wordBytes=4, addressBits=8)
        n = A.normalize_region(sp, reg("a", 2, 3))
        self.assertEqual((n["start"], n["end"]), (8, 20))
        self.assertEqual(A.find_overlaps(sp, [reg("a", 0, 4), reg("b", 4, 4)])["status"], "ok")

    def test_decode_miss_permission_separate(self):
        regs = [reg("a", 0x1000, 0x100, permissions={"read": True, "write": False})]
        sp = space(errorSpec={"decodeMiss": {"response": "DECERR", "sideEffect": "none"},
                              "permission": {"response": "SLVERR"}})
        miss = A.check_access(sp, regs, {"address": 0x2000, "lengthBytes": 4, "operation": "read"})
        self.assertEqual([e["kind"] for e in miss["events"]], ["decodeMiss"])
        self.assertEqual(miss["events"][0]["sideEffect"], "none")
        deny = A.check_access(sp, regs, {"address": 0x1000, "lengthBytes": 4, "operation": "write"})
        self.assertEqual([e["kind"] for e in deny["events"]], ["permission"])
        self.assertEqual(deny["events"][0]["sideEffect"], "unknown")
        edge = A.check_access(sp, regs, {"address": 0xFFF, "lengthBytes": 2, "operation": "read"})
        self.assertEqual({e["kind"] for e in edge["events"]}, {"decodeMiss", "crossing"})

    def test_unknown_when_evidence_missing(self):
        acc = {"address": 0x1000, "lengthBytes": 4, "operation": "read"}
        noperm = [reg("a", 0x1000, 0x100, permissions=None)]
        self.assertEqual(A.check_access(space(), noperm, acc)["status"], "unknown")
        regs = [reg("a", 0x1000, 0x100)]
        self.assertEqual(A.check_access(space(), regs, dict(acc, burstKind="wrap"))["status"], "unknown")
        self.assertEqual(A.check_access(space(), regs, dict(acc, operation=None))["status"], "unknown")
        self.assertEqual(A.check_access(space(), regs, dict(acc, lengthBytes=0))["status"], "unknown")
        self.assertEqual(A.check_access(space(), regs, dict(acc, burstKind="incr"))["status"], "ok")
        self.assertEqual(A.check_access(space(), [reg("a", None, 4)], acc)["status"], "unknown")

    def test_overlapping_decode_priority(self):
        acc = {"address": 0x1000, "lengthBytes": 4, "operation": "read"}
        a, b = reg("a", 0x1000, 0x100, priority=1), reg("b", 0x1000, 0x100, priority=2)
        r = A.check_access(space(), [a, b], acc)
        self.assertEqual((r["status"], r["regions"]), ("ok", ["b"]))
        self.assertEqual(A.check_access(space(), [a, dict(b, priority=1)], acc)["status"], "unknown")
        self.assertEqual(A.check_access(space(), [a, dict(b, priority=None)], acc)["status"], "unknown")

from address_space import analyze_space, check_access


def R(i, base, size, **kw):
    return dict(dict(id=i, base=base, size=size, decodeAnchor=f"rtl:{i}", errorSpecAnchor=f"spec:{i}",
                     decodeCondition="always"), **kw)


def aspace(*regions, bits=16):
    return analyze_space({"addressBits": bits, "unit": "byte", "regions": list(regions)}, "s1", "p1")


class AnalyzedAddressSpaceTests(unittest.TestCase):
    def test_sweep_handles_unsorted_nested_and_adjacent_regions(self):
        regions = [R("C", 16, 4), R("B", 4, 4), R("A", 0, 16), R("D", 24, 2)]
        result = aspace(*regions)
        self.assertEqual({frozenset(o["regions"]) for o in result["overlaps"]}, {frozenset(("A", "B"))})

    def test_word_normalization_and_partial_priority_crossing(self):
        a = analyze_space(dict(unit='word', wordBytes=4, addressBits=8, regions=[
            dict(id='A', base=0, size=8, permissions=['read'], priority=1, decodeCondition='always'),
            dict(id='B', base=2, size=2, permissions=['read'], priority=2, decodeCondition='always')]))
        self.assertEqual((a['regions'][1]['base'], a['regions'][1]['end']), (8, 16))
        self.assertEqual(check_access(a, dict(address=1, lengthBytes=8, operation='read'))['result'], 'crossing')
        self.assertEqual(check_access(a, dict(address=2, lengthBytes=4, operation='read'))['result'], 'hit')

    def test_huge_width_is_checked_by_bit_length(self):
        a = aspace(R('A', 0, 1, permissions=['read']), bits=10**9)
        self.assertEqual(check_access(a, dict(address=0, lengthBytes=1, operation='read'))['result'], 'hit')

    def test_d01_adjacent_not_overlap(self):
        self.assertEqual(aspace(R("a", 0x1000, 0x100), R("b", 0x1100, 0x100))["overlaps"], [])

    def test_d02_overlap_priority_unknown(self):
        o = aspace(R("a", 0x1000, 0x100), R("b", 0x1080, 0x100))["overlaps"]
        self.assertEqual((o[0]["kind"], o[0]["start"], o[0]["end"], o[0]["decodeWinner"]),
                         ("overlap", 0x1080, 0x1100, "unknown"))

    def test_priority_decides_only_when_given(self):
        o = aspace(R("a", 0, 16, priority=1), R("b", 8, 16, priority=2))["overlaps"]
        self.assertEqual(o[0]["decodeWinner"], "b")
        o = aspace(R("a", 0, 16, priority=1), R("b", 8, 16, priority=1))["overlaps"]
        self.assertEqual(o[0]["decodeWinner"], "unknown")

    def test_d03_crossing(self):
        a = aspace(R("a", 0x1000, 0x100, permissions=["read"]), R("b", 0x1100, 0x100))
        self.assertEqual(check_access(a, {"address": 0x10ff, "lengthBytes": 2, "operation": "read"})["result"], "crossing")
        self.assertEqual(check_access(a, {"address": 0x10fe, "lengthBytes": 2, "operation": "read"})["result"], "hit")

    def test_d04_alias_separate(self):
        o = aspace(R("a", 0, 16), R("b", 0, 16, aliasRef="a"))["overlaps"]
        self.assertEqual(o[0]["kind"], "alias")

    def _alias_verdict(self, trs, **kw):
        s = {"addressBits": 16, "unit": "byte", "translations": trs, "regions": [
            R("a", 0, 16, priority=1),
            R("b", 0, 16, aliasRef="a", translationRef="t", **kw)]}
        return analyze_space(s, "s1", "p1")["overlaps"][0]

    def test_analyzed_alias_requires_anchor_mode_priority(self):
        tr = {"t": {"id": "t", "kind": "remap"}}
        ok = self._alias_verdict(tr, anchor="spec#1", priority=2)
        self.assertEqual(ok["aliasVerdict"], "explicit_alias")
        self.assertEqual(self._alias_verdict(tr, priority=2)["aliasVerdict"], "unknown")
        self.assertEqual(self._alias_verdict({}, anchor="spec#1", priority=2)["aliasVerdict"], "unknown")
        self.assertEqual(self._alias_verdict(tr, anchor="spec#1")["aliasVerdict"], "unknown")
        self.assertEqual(self._alias_verdict(tr, anchor="spec#1", priority=1)["aliasVerdict"], "conflict")
        self.assertIsNone(aspace(R("a", 0, 16), R("b", 8, 16))["overlaps"][0]["aliasVerdict"])

    def test_evaluate_evidence_stale_on_change(self):
        from address_space import evaluate_evidence
        r = check_access(aspace(R("a", 0, 16, permissions=["read"])), {"address": 0, "lengthBytes": 1, "operation": "read"})
        self.assertEqual(evaluate_evidence(r, "s1", "p1")["state"], "current")
        self.assertEqual(evaluate_evidence(r, "s2", "p1")["state"], "stale")
        self.assertEqual(evaluate_evidence(r, "s1", "p2")["state"], "stale")

    def test_d05_overflow(self):
        a = aspace(R("a", 0xff00, 0x100))
        self.assertEqual(a["regions"][0]["status"], "ok")
        self.assertEqual(aspace(R("a", 0xff00, 0x101))["regions"][0]["status"], "invalid")
        self.assertEqual(check_access(a, {"address": 0xffff, "lengthBytes": 2})["result"], "out_of_space")
        big = aspace(R("a", 2**64 - 1, 1), bits=64)
        self.assertEqual(big["regions"][0]["status"], "ok")

    def test_unknown_not_zero(self):
        a = aspace(R("a", None, 16), R("b", 0x1000, 0x100, permissions=["read"]))
        self.assertEqual(a["regions"][0]["status"], "unknown")
        self.assertEqual(check_access(a, {"address": 0x5000, "lengthBytes": 1})["result"], "unknown")
        self.assertEqual(check_access(a, {"address": 0x1000, "lengthBytes": 1, "operation": "read"})["result"], "unknown")
        full = aspace(R("a", 0, 16, permissions=["read"]))
        self.assertEqual(check_access(full, {"address": 0, "lengthBytes": 1, "operation": "read"})["result"], "hit")

    def test_invalid_and_missing(self):
        self.assertEqual(aspace(R("a", 0, 0))["regions"][0]["status"], "invalid")
        self.assertEqual(analyze_space({"unit": "word", "regions": []})["status"], "unknown")
        self.assertEqual(analyze_space({"unit": "byte", "regions": []})["status"], "unknown")
        a = aspace(R("a", 0, 16))
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 0})["result"], "invalid")
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 4, "burstKind": "wrap"})["result"], "unknown")

    def test_regions_key_missing_is_unknown_not_decode_miss(self):
        sp = {"addressBits": 16, "unit": "byte"}
        self.assertEqual(analyze_space(sp)["status"], "unknown")
        self.assertEqual(check_access(analyze_space(sp), {"address": 0, "lengthBytes": 1, "operation": "read"})["result"],
                         "unknown")

    def test_miss_and_permission(self):
        a = aspace(R("a", 0, 16, permissions=["read"]))
        self.assertEqual(check_access(a, {"address": 0x100, "lengthBytes": 1})["result"], "decode_miss")
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 1, "operation": "write"})["result"], "permission_denied")
        r = check_access(aspace(R("a", 0, 16)), {"address": 0, "lengthBytes": 1, "operation": "read"})
        self.assertEqual(r["reason"], "permissions not specified")

    def test_alias_mode_value_must_be_known(self):
        self.assertEqual(self._alias_verdict({"t": {"id": "t", "kind": "zzz"}}, anchor="spec#1", priority=2)["aliasVerdict"], "unknown")

    def test_translation_ref_unresolved_is_unknown(self):
        regs = [reg("a", 0x1000, 0x100), reg("b", 0x1080, 0x100, translationRef="missing")]
        self.assertEqual(A.find_overlaps(space(), regs, {})["status"], "unknown")
        self.assertEqual(A.find_overlaps(space(), regs, {"missing": {"kind": "remap"}})["status"], "violation")

    def test_partial_overlap_is_judged_per_byte(self):
        a = aspace(R("a", 0, 16, permissions=["read"], priority=1), R("b", 4, 4, permissions=None, priority=2))
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 16, "operation": "read"})["result"], "crossing")
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 4, "operation": "read"})["result"], "hit")
        self.assertEqual(check_access(a, {"address": 4, "lengthBytes": 4, "operation": "read"})["result"], "unknown")
        b = aspace(R("a", 0, 8, permissions=["read"], priority=1), R("b", 4, 8, permissions=["read"], priority=2))
        self.assertEqual(check_access(b, {"address": 0, "lengthBytes": 8, "operation": "read"})["result"], "crossing")
        c = aspace(R("a", 0, 16, permissions=["read"], priority=1), R("b", 4, 4, permissions=["read"], priority=1))
        self.assertEqual(check_access(c, {"address": 4, "lengthBytes": 4, "operation": "read"})["result"], "unknown")

    def test_events_separate_response_and_side_effect(self):
        spec = {"decodeMiss": {"response": "DECERR", "sideEffect": "none"}}
        a = analyze_space({"addressBits": 16, "unit": "byte", "errorSpec": spec,
                           "regions": [R("a", 0, 2, permissions=["read"])]}, "s1", "p1")
        r = check_access(a, {"address": 1, "lengthBytes": 2, "operation": "read"})
        self.assertEqual(r["result"], "crossing")
        kinds = {e["kind"]: e for e in r["events"]}
        self.assertEqual((kinds["decodeMiss"]["response"], kinds["decodeMiss"]["sideEffect"]), ("DECERR", "none"))
        self.assertEqual(kinds["crossing"]["sideEffect"], "unknown")

    def test_permission_and_crossing_reported_together(self):
        a = aspace(R("a", 0, 4, permissions=["read", "write"], priority=1), R("b", 4, 4, permissions=["read"], priority=2))
        r = check_access(a, {"address": 2, "lengthBytes": 4, "operation": "write"})
        self.assertEqual({e["kind"] for e in r["events"]}, {"permission", "crossing"})
        self.assertEqual(r["result"], "crossing")

    def test_missing_operation_or_decode_condition_is_unknown(self):
        a = aspace(R("a", 0, 16, permissions=["read"]))
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 1})["result"], "unknown")
        b = aspace(R("a", 0, 16, permissions=["read"], decodeCondition="table"))
        self.assertEqual(check_access(b, {"address": 0, "lengthBytes": 1, "operation": "read"})["result"], "unknown")

    def test_carries_snapshot_profile_and_evidence(self):
        r = check_access(aspace(R("a", 0, 16, permissions=["read"])), {"address": 0, "lengthBytes": 1, "operation": "read"})
        self.assertEqual((r["snapshot"], r["profile"], r["evidence"][0]["decodeAnchor"]), ("s1", "p1", "rtl:a"))


class EvidenceForAccess(unittest.TestCase):
    READ = {"address": 0, "lengthBytes": 1, "operation": "read"}

    def test_remap_only_region_with_resolved_mode_is_hit(self):
        sp = {"addressBits": 16, "unit": "byte", "translations": [{"id": "t", "kind": "remap"}],
              "regions": [R("a", 0, 16, permissions=["read"], translationRef="t")]}
        self.assertEqual(check_access(analyze_space(sp), self.READ)["result"], "hit")

    def test_remap_only_region_with_unresolved_reference_is_unknown(self):
        self.assertEqual(check_access(aspace(R("a", 0, 16, permissions=["read"], translationRef="missing")),
                                      self.READ)["result"], "unknown")

    def test_alias_with_mode_outside_vocabulary_is_unknown(self):
        sp = {"addressBits": 16, "unit": "byte", "translations": [{"id": "t", "kind": "zzz"}],
              "regions": [R("a", 0, 16, permissions=["read"], priority=2),
                          R("b", 0, 16, permissions=["read"], priority=1, aliasRef="a",
                            translationRef="t", anchor="spec#1")]}
        self.assertEqual(check_access(analyze_space(sp), self.READ)["result"], "unknown")

    def test_alias_without_anchor_is_unknown(self):
        sp = {"addressBits": 16, "unit": "byte", "translations": [{"id": "t", "kind": "remap"}],
              "regions": [R("a", 0, 16, permissions=["read"], priority=2),
                          R("b", 0, 16, permissions=["read"], priority=1, aliasRef="a", translationRef="t")]}
        self.assertEqual(check_access(analyze_space(sp), self.READ)["result"], "unknown")

    def test_access_outside_invalid_region_is_still_decoded(self):
        regs = [R("a", 0, 0x10, permissions=["read"]), R("bad", 0x8000, 0x9000, permissions=["read"])]
        self.assertEqual(check_access(aspace(*regs), {"address": 0x10, "lengthBytes": 1, "operation": "read"})["result"],
                         "decode_miss")

    def test_access_touching_invalid_region_is_unknown_not_decode_miss(self):
        regs = [R("a", 0, 0x10, permissions=["read"]), R("bad", 0x8000, 0x9000, permissions=["read"])]
        self.assertEqual(check_access(aspace(*regs), {"address": 0x8000, "lengthBytes": 1, "operation": "read"})["result"],
                         "unknown")


if __name__ == "__main__":
    unittest.main()

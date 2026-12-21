import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import address_space as A

RW = {"read": True, "write": True, "execute": False}


def space(**kw):
    s = {"addressBits": 32, "unit": "byte"}
    s.update(kw)
    return s


def reg(i, base, size, **kw):
    r = {"id": i, "base": base, "size": size, "permissions": RW, "priority": 1}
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
        tr = {"t": {"kind": "alias"}}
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


if __name__ == "__main__":
    unittest.main()

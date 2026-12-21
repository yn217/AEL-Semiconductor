import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from address_space import analyze_space, check_access


def R(i, base, size, **kw):
    return dict(id=i, base=base, size=size, decodeAnchor=f"rtl:{i}", errorSpecAnchor=f"spec:{i}", **kw)


def space(*regions, bits=16):
    return analyze_space({"addressBits": bits, "unit": "byte", "regions": list(regions)}, "s1", "p1")


class AddressSpace(unittest.TestCase):
    def test_d01_adjacent_not_overlap(self):
        self.assertEqual(space(R("a", 0x1000, 0x100), R("b", 0x1100, 0x100))["overlaps"], [])

    def test_d02_overlap_priority_unknown(self):
        o = space(R("a", 0x1000, 0x100), R("b", 0x1080, 0x100))["overlaps"]
        self.assertEqual((o[0]["kind"], o[0]["start"], o[0]["end"], o[0]["decodeWinner"]),
                         ("overlap", 0x1080, 0x1100, "unknown"))

    def test_priority_decides_only_when_given(self):
        o = space(R("a", 0, 16, priority=1), R("b", 8, 16, priority=2))["overlaps"]
        self.assertEqual(o[0]["decodeWinner"], "b")
        o = space(R("a", 0, 16, priority=1), R("b", 8, 16, priority=1))["overlaps"]
        self.assertEqual(o[0]["decodeWinner"], "unknown")

    def test_d03_crossing(self):
        a = space(R("a", 0x1000, 0x100, permissions=["read"]), R("b", 0x1100, 0x100))
        self.assertEqual(check_access(a, {"address": 0x10ff, "lengthBytes": 2, "operation": "read"})["result"], "crossing")
        self.assertEqual(check_access(a, {"address": 0x10fe, "lengthBytes": 2, "operation": "read"})["result"], "hit")

    def test_d04_alias_separate(self):
        o = space(R("a", 0, 16), R("b", 0, 16, aliasRef="a"))["overlaps"]
        self.assertEqual(o[0]["kind"], "alias")

    def test_d05_overflow(self):
        a = space(R("a", 0xff00, 0x100))
        self.assertEqual(a["regions"][0]["status"], "ok")
        self.assertEqual(space(R("a", 0xff00, 0x101))["regions"][0]["status"], "invalid")
        self.assertEqual(check_access(a, {"address": 0xffff, "lengthBytes": 2})["result"], "out_of_space")
        big = space(R("a", 2**64 - 1, 1), bits=64)
        self.assertEqual(big["regions"][0]["status"], "ok")

    def test_unknown_not_zero(self):
        a = space(R("a", None, 16), R("b", 0x1000, 0x100, permissions=["read"]))
        self.assertEqual(a["regions"][0]["status"], "unknown")
        self.assertEqual(check_access(a, {"address": 0x5000, "lengthBytes": 1})["result"], "unknown")
        self.assertEqual(check_access(a, {"address": 0x1000, "lengthBytes": 1, "operation": "read"})["result"], "hit")

    def test_invalid_and_missing(self):
        self.assertEqual(space(R("a", 0, 0))["regions"][0]["status"], "invalid")
        self.assertEqual(analyze_space({"unit": "word", "regions": []})["status"], "unknown")
        self.assertEqual(analyze_space({"unit": "byte", "regions": []})["status"], "unknown")
        a = space(R("a", 0, 16))
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 0})["result"], "invalid")
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 4, "burstKind": "wrap"})["result"], "unknown")

    def test_miss_and_permission(self):
        a = space(R("a", 0, 16, permissions=["read"]))
        self.assertEqual(check_access(a, {"address": 0x100, "lengthBytes": 1})["result"], "decode_miss")
        self.assertEqual(check_access(a, {"address": 0, "lengthBytes": 1, "operation": "write"})["result"], "permission_denied")
        r = check_access(space(R("a", 0, 16)), {"address": 0, "lengthBytes": 1, "operation": "read"})
        self.assertEqual(r["reason"], "permissions not specified")

    def test_carries_snapshot_profile_and_evidence(self):
        r = check_access(space(R("a", 0, 16, permissions=["read"])), {"address": 0, "lengthBytes": 1, "operation": "read"})
        self.assertEqual((r["snapshot"], r["profile"], r["evidence"][0]["decodeAnchor"]), ("s1", "p1", "rtl:a"))


if __name__ == "__main__":
    unittest.main()

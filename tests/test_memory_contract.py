"""#326 / docs/42 §9.2 memory analysis rules; MEM-D01..D05 on provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import memory_contract as mc

MEM = dict(depth=16, width=32, bankCount=4, addressMapping="low_interleave")
PORT = dict(writeMaskGranularity=8)


class MemoryContract(unittest.TestCase):
    def test_address_and_mask_checks(self):
        self.assertEqual(mc.check_address(MEM, 15)["status"], "in_range")
        self.assertEqual(mc.check_address(MEM, 16)["status"], "out_of_range")
        self.assertEqual(mc.check_address(MEM, -1)["status"], "out_of_range")
        self.assertEqual(mc.check_address(MEM, True)["status"], "unknown")
        self.assertEqual(mc.check_address({}, 0)["status"], "unknown")
        self.assertEqual(mc.check_mask(MEM, PORT, 0b1111)["status"], "ok")
        self.assertEqual(mc.check_mask(MEM, PORT, 0b10000)["status"], "out_of_range")
        self.assertEqual(mc.check_mask(MEM, dict(writeMaskGranularity=12), 1)["status"], "bad_granularity")
        self.assertEqual(mc.check_mask(MEM, {}, 1)["status"], "unknown")

    def test_bank_row_mapping(self):
        self.assertEqual(mc.bank_row(MEM, 6), dict(status="ok", bank=2, row=1))
        high = dict(MEM, addressMapping="high_partition")
        self.assertEqual(mc.bank_row(high, 6), dict(status="ok", bank=1, row=2))
        self.assertEqual(mc.bank_row(dict(MEM, bankCount=1), 6)["bank"], 0)
        self.assertEqual(mc.bank_row(dict(MEM, addressMapping=None), 6)["status"], "unknown")
        self.assertEqual(mc.bank_row(MEM, 99)["status"], "unknown")
        self.assertEqual(mc.bank_row(dict(MEM, bankCount=3), 1)["status"], "unknown")
        self.assertIn("DEPTH_NOT_DIVISIBLE_BY_BANKS", [f["code"] for f in mc.check_memory(dict(MEM, bankCount=3))])

    def test_pair_classification(self):
        c = lambda a, b: mc.classify_pair(MEM, a, b)
        self.assertEqual(c(dict(address=5, mask=3), dict(address=5, mask=6)),
                         dict(addressRelation="same_address", maskRelation="overlap"))
        self.assertEqual(c(dict(address=5, mask=1), dict(address=5, mask=2))["maskRelation"], "disjoint")
        self.assertEqual(c(dict(address=1), dict(address=5))["addressRelation"], "same_bank_diff_address")
        self.assertEqual(c(dict(address=1), dict(address=2))["addressRelation"], "diff_bank")
        self.assertEqual(c(dict(address=5), dict(address=5))["maskRelation"], "unknown")
        self.assertEqual(c(dict(address=5), dict(address=99))["addressRelation"], "unknown")

    def test_read_latency_points_are_distinct(self):
        t = mc.read_timing(10, 2, 13)
        self.assertEqual((t["acceptCycle"], t["presentCycle"], t["consumeCycle"], t["status"]), (10, 12, 13, "ok"))
        self.assertEqual(mc.read_timing(10, 2)["status"], "unknown")
        self.assertEqual(mc.read_timing(10, 2, 11)["status"], "consume_before_present")
        self.assertIsNone(mc.read_timing(None, 2)["presentCycle"])
        self.assertEqual(mc.read_timing(1, -1)["status"], "unknown")

    def test_d01_d03_read_response_and_update_are_separate(self):
        wr = dict(writeResult="written")
        old = mc.collide(dict(readResult="old", **wr), 0x12, 0x34, 0x99)
        self.assertEqual((old["read"]["value"], old["update"]["value"]), (0x12, 0x34))     # D01
        new = mc.collide(dict(readResult="new", **wr), 0x12, 0x34, 0x99)
        self.assertEqual(new["read"]["value"], 0x34)                                      # D02
        hold = mc.collide(dict(readResult="no_change", **wr), 0x12, 0x34, 0x99)
        self.assertEqual((hold["read"]["value"], hold["update"]["value"]), (0x99, 0x34))   # D03
        blocked = mc.collide(dict(readResult="old", writeResult="not_written"), 0x12, 0x34, 0)
        self.assertEqual(blocked["update"]["value"], 0x12)
        und = mc.collide(dict(readResult="undefined", writeResult="undefined"), 1, 2, 3)
        self.assertEqual((und["read"]["status"], und["update"]["status"]), ("undefined", "undefined"))
        unk = mc.collide(dict(readResult="unknown"), 1, 2, 3)
        self.assertEqual((unk["read"]["status"], unk["update"]["status"]), ("unknown", "unknown"))
        with self.assertRaises(ValueError):
            mc.collide({}, 1, 2, 3)

    def test_d04_duplicate_write_priority(self):
        a, b = dict(address=5, mask=3), dict(address=5, mask=6)
        self.assertEqual(mc.diagnose_write_write(MEM, a, b)["code"], "MISSING_WRITE_PRIORITY")
        self.assertEqual(mc.diagnose_write_write(MEM, a, b, "port_b")["status"], "resolved")
        self.assertEqual(mc.diagnose_write_write(MEM, a, dict(address=5, mask=4))["status"], "no_conflict")
        self.assertEqual(mc.diagnose_write_write(MEM, a, dict(address=6, mask=3))["status"], "no_conflict")
        self.assertEqual(mc.diagnose_write_write(MEM, dict(address=5), b)["status"], "unknown")

    def test_d05_cross_domain(self):
        a, b = dict(domainRef="clkA"), dict(domainRef="clkB")
        self.assertEqual(mc.check_common_edge(a, b, True)["status"], "violation")
        self.assertEqual(mc.check_common_edge(a, b)["status"], "timing_undefined")
        self.assertEqual(mc.check_common_edge(a, a, True)["status"], "same_domain")
        self.assertEqual(mc.check_common_edge(a, {})["status"], "unknown")


if __name__ == "__main__":
    unittest.main()

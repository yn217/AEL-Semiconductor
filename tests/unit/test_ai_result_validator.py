import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_result_validator import check_auto_execution, validate_results

IDS = [f"O{i}" for i in range(100)]


def rec(i, **kw):
    r = {"obligationId": f"O{i}", "sourceRevision": "R1", "inputDigest": "D", "evidence": ["e"]}
    r.update(kw)
    return json.dumps(r)


def run(lines, trailer=None, ids=IDS):
    return validate_results("\n".join(lines).encode(), ids, "R1", "D", trailer)


class Tests(unittest.TestCase):
    def test_unknown_capability_forces_manual(self):
        p = {"capabilities": {"nonInteractive": "UNKNOWN", "structuredOutput": "SUPPORTED"}}
        r = check_auto_execution(p)
        self.assertEqual(r["mode"], "manual")
        self.assertEqual(r["blocked"], {"nonInteractive": "UNKNOWN"})
        self.assertEqual(check_auto_execution({})["mode"], "manual")
        ok = {"capabilities": {"nonInteractive": "SUPPORTED", "structuredOutput": "SUPPORTED"}}
        self.assertEqual(check_auto_execution(ok)["mode"], "automatic")

    def test_spec_example_duplicates_and_invalid(self):
        lines = [rec(i) for i in range(86)] + [rec(0)] * 5 + ["{bad"] * 4
        r = run(lines)
        self.assertEqual((r["validCount"], r["remainingCount"], len(r["duplicates"]), len(r["invalid"])),
                         (86, 14, 5, 4))
        self.assertEqual(r["state"], "PARTIAL")

    def test_complete_requires_trailer(self):
        lines = [rec(i) for i in range(100)]
        self.assertEqual(run(lines)["state"], "PARTIAL")
        self.assertEqual(run(lines, {"complete": True})["state"], "COMPLETE")

    def test_mismatch_missing_evidence_outside_dupkey(self):
        r = run([rec(1, sourceRevision="R0"), rec(2, evidence=[]), rec(500),
                 '{"obligationId":"O3","obligationId":"O3"}', rec(4)])
        self.assertEqual(r["validCount"], 1)
        self.assertEqual(r["outsideExpected"], ["O500"])
        self.assertEqual(len(r["invalid"]), 3)

    def test_bad_utf8(self):
        r = validate_results(b"\xff\xfe", IDS, "R1", "D")
        self.assertEqual(r["invalid"][0]["reason"], "invalid-utf8")
        self.assertEqual(r["remainingCount"], 100)

    def test_valid_lines_survive_corruption_without_completion(self):
        raw = rec(0).encode() + b"\n\xff\n" + rec(1).encode()
        r = validate_results(raw, ["O0", "O1"], "R1", "D", {"complete": True})
        self.assertEqual((r["validCount"], r["remainingCount"], r["state"]), (2, 0, "PARTIAL"))
        self.assertEqual(r["invalid"][0]["line"], 2)
        self.assertEqual(run([rec(0), rec(0)], {"complete": True}, ["O0"])["state"], "PARTIAL")

    def test_resume_remaining_only(self):
        r = run([rec(i) for i in range(60)])
        self.assertEqual(r["remainingCount"], 40)
        r2 = run([rec(i) for i in range(60, 100)], {"complete": True}, ids=r["remaining"])
        self.assertEqual(r2["state"], "COMPLETE")


if __name__ == "__main__":
    unittest.main()

import unittest

from sael.core.dft_contract import external_report


class DftReportSourceTest(unittest.TestCase):
    def test_current_and_stale_reports_keep_original_anchor(self):
        tests = [dict(id="T1", anchorRef="SPEC-1", memoryRef="M1")]
        result = dict(testRef="T1", result="fail", snapshot="S1", profile="P1", anchorRef="REPORT-1")
        for snapshot, expected in (("S1", "fail"), ("S0", "stale")):
            row = external_report(tests, dict(results=[dict(result, snapshot=snapshot)]), "P1", "S1")["rows"][0]
            self.assertEqual(row["result"], expected)
            self.assertEqual(row["anchorRef"], "SPEC-1")
            self.assertEqual(row["reportAnchorRef"], "REPORT-1")

    def test_missing_or_invalid_report_anchor_is_not_a_link(self):
        for anchor in (None, "", dict(status="unknown")):
            result = dict(testRef="T1", result="pass", snapshot="S1", profile="P1", anchorRef=anchor)
            row = external_report([dict(id="T1")], dict(results=[result]), "P1", "S1")["rows"][0]
            self.assertNotIn("reportAnchorRef", row)


if __name__ == "__main__":
    unittest.main()

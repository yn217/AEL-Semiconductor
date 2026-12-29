import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser_scale import selection_report

VALUES = [1.0, 2.0, 3.0]
FOLLOW_KEYS = {"selectionToApprovedRTLPaint", "selectionToBothPanesPaint"}
EXPLICIT_KEYS = {"explicitCandidateToRTLPaint", "selectionAndExplicitCandidateToPaint"}


def follow_selection(warm=False):
    keys = ("spec", "rtl", "total", "httpWait", "httpTransfer", "render")
    data = {k: list(VALUES) for k in keys}
    if warm:
        data["firstPass"] = {k: list(VALUES) for k in keys}
    return data


def explicit_selection():
    return {k: list(VALUES) for k in ("spec", "candidate", "total")}


class SelectionReportSeparation(unittest.TestCase):
    def test_revisit_target_requires_verified_display(self):
        sel = follow_selection(True)
        sel['firstPass']['windowCoreMs'] = [None, None, None]
        sel['rtl'] = [140, 150, 151]
        self.assertIsNone(selection_report(sel, True, True)['revisitTargetComparison']['withinTarget'])
        sel['domOracleVerified'] = [True, True, True]
        result = selection_report(sel, True, True)['revisitTargetComparison']
        self.assertEqual(result['goalMs'], 150)
        self.assertFalse(result['withinTarget'])
        sel['rtl'] = [140, 149, 150]
        self.assertTrue(selection_report(sel, True, True)['revisitTargetComparison']['withinTarget'])

    def test_window_core_timing_is_optional_and_separate(self):
        sel = follow_selection()
        self.assertIsNone(selection_report(sel, True)["approvedFollowBreakdown"]["windowCore"])
        sel["windowCoreMs"] = [0.0, 1.0, 2.0]
        result = selection_report(sel, True)["approvedFollowBreakdown"]["windowCore"]
        self.assertEqual(result["maxMs"], 2.0)

    def test_window_core_with_missing_window_requests_keeps_present_samples(self):
        sel = follow_selection()
        sel["windowCoreMs"] = [None, 1.0, 3.0]
        breakdown = selection_report(sel, True)["approvedFollowBreakdown"]
        self.assertEqual(breakdown["windowCore"]["maxMs"], 3.0)
        self.assertEqual(breakdown["windowCoreMissingSamples"], 1)

    def test_window_core_all_missing_reports_no_value_and_full_count(self):
        sel = follow_selection()
        sel["windowCoreMs"] = [None, None, None]
        breakdown = selection_report(sel, True)["approvedFollowBreakdown"]
        self.assertIsNone(breakdown["windowCore"])
        self.assertEqual(breakdown["windowCoreMissingSamples"], 3)

    def test_auto_follow_has_no_explicit_candidate_keys(self):
        for warm in (False, True):
            report = selection_report(follow_selection(warm), True, warm)
            self.assertTrue(FOLLOW_KEYS <= report.keys())
            self.assertFalse(EXPLICIT_KEYS & report.keys())
            self.assertEqual(report["scope"].split(";")[0], "Approved automatic follow")
            self.assertIsNotNone(report["approvedFollowBreakdown"])

    def test_explicit_click_has_no_approved_follow_keys(self):
        report = selection_report(explicit_selection(), False)
        self.assertTrue(EXPLICIT_KEYS <= report.keys())
        self.assertFalse(FOLLOW_KEYS & report.keys())
        self.assertIsNone(report["approvedFollowBreakdown"])
        self.assertIsNone(report["firstPass"])
        self.assertEqual(report["scope"].split(";")[0], "Explicit implementation link click")

    def test_follow_numbers_come_only_from_rtl_series(self):
        sel = follow_selection()
        sel["rtl"] = [10.0, 20.0, 30.0]
        sel["candidate"] = [900.0, 900.0, 900.0]
        report = selection_report(sel, True)
        self.assertEqual(report["selectionToApprovedRTLPaint"]["maxMs"], 30.0)

    def test_explicit_numbers_come_only_from_candidate_series(self):
        sel = explicit_selection()
        sel["candidate"] = [10.0, 20.0, 30.0]
        sel["rtl"] = [900.0, 900.0, 900.0]
        report = selection_report(sel, False)
        self.assertEqual(report["explicitCandidateToRTLPaint"]["maxMs"], 30.0)

    def test_wrong_mode_input_is_rejected(self):
        with self.assertRaises(KeyError):
            selection_report(explicit_selection(), True)
        with self.assertRaises(KeyError):
            selection_report(follow_selection(), False)


if __name__ == "__main__":
    unittest.main()

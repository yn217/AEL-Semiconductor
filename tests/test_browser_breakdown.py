import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_scale import follow_breakdown, union_ms


def entry(start, request, response_start, end, path="/api/window", core=None):
    data = {"path": path, "startTime": start, "requestStart": request,
            "responseStart": response_start, "responseEnd": end}
    if core is not None:
        data["windowCore"] = core
    return data


class FollowBreakdownOracle(unittest.TestCase):
    def test_normal_split_adds_up_to_wall_time(self):
        entries = [entry(10, 11, 14, 20, core=[2.0])]
        result = follow_breakdown(entries, 0, 30)
        self.assertEqual(result["httpWait"], 3)
        self.assertEqual(result["httpTransfer"], 6)
        self.assertEqual(result["render"], 30 - 10)
        self.assertEqual(result["windowCoreMs"], 2.0)

    def test_overlapping_requests_are_not_double_counted(self):
        entries = [entry(10, 10, 12, 20), entry(11, 11, 15, 18)]
        result = follow_breakdown(entries, 0, 30)
        self.assertEqual(result["httpWait"], 5)
        self.assertEqual(result["httpTransfer"], 8)
        self.assertEqual(result["render"], 20)

    def test_union_merges_overlaps_and_ignores_empty_spans(self):
        self.assertEqual(union_ms([(0, 5), (3, 8), (8, 8), (10, 9)]), 8)
        self.assertEqual(union_ms([]), 0)

    def test_requests_outside_window_or_not_api_are_excluded(self):
        entries = [entry(-5, 0, 1, 4), entry(10, 10, 12, 40), entry(10, 10, 12, 20, path="/assets/app.js")]
        result = follow_breakdown(entries, 0, 30)
        self.assertEqual(result["httpTransfer"], 0)
        self.assertEqual(result["render"], 30)
        self.assertIsNone(result["windowCoreMs"])

    def test_missing_response_timing_falls_back_to_response_end(self):
        entries = [entry(10, None, None, 20)]
        result = follow_breakdown(entries, 0, 30)
        self.assertEqual(result["httpWait"], 10)
        self.assertEqual(result["httpTransfer"], 0)

    def test_render_never_negative_when_requests_exceed_window(self):
        entries = [entry(0, 0, 5, 20)]
        result = follow_breakdown(entries, 0, 20)
        self.assertEqual(result["render"], 0)

    def test_no_requests_yields_all_render(self):
        result = follow_breakdown([], 5, 25)
        self.assertEqual((result["httpWait"], result["httpTransfer"], result["render"]), (0, 0, 20))


if __name__ == "__main__":
    unittest.main()

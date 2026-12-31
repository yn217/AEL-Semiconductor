from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_coverage_map as m

BOX = [0, 0, 595, 842]
R = [{"bbox": [60, 620, 520, 660]}]


def el(**kw):
    d = dict(targetType="PARAGRAPH", regions=R, expectedCount=30, processedCount=0)
    d.update(kw)
    return d


class TransformTest(unittest.TestCase):
    def test_roundtrip_all_rotations(self):
        for rot in (0, 90, 180, 270):
            for zoom, dpr in ((1, 1), (1.5, 2)):
                mx = m.page_matrix(BOX, rot, zoom, dpr)
                x, y = m.from_viewport(mx, *m.to_viewport(mx, 100, 700))
                self.assertAlmostEqual(x, 100)
                self.assertAlmostEqual(y, 700)

    def test_page_corners_land_in_viewport(self):
        mx = m.page_matrix(BOX, 0, 1, 1)
        self.assertEqual(m.to_viewport(mx, 0, 842), (0, 0))
        for rot, size in ((90, (842, 595)), (180, (595, 842)), (270, (842, 595))):
            mx = m.page_matrix(BOX, rot, 1, 1)
            pts = [m.to_viewport(mx, x, y) for x in (0, 595) for y in (0, 842)]
            self.assertEqual((max(p[0] for p in pts), max(p[1] for p in pts)), size)
            self.assertEqual((min(p[0] for p in pts), min(p[1] for p in pts)), (0, 0))

    def test_cropbox_offset_and_zoom(self):
        mx = m.page_matrix([10, 20, 110, 220], 0, 2, 1)
        self.assertEqual(m.to_viewport(mx, 10, 220), (0, 0))
        self.assertEqual(m.bbox_to_viewport(mx, [10, 20, 110, 220]), (0, 0, 200, 400))

    def test_invalid(self):
        for args in ((BOX, 45, 1, 1), (BOX, 0, 0, 1), ([0, 0, 0, 5], 0, 1, 1)):
            with self.assertRaises(ValueError):
                m.page_matrix(*args)


class StateTest(unittest.TestCase):
    def test_stale_or_provisional_approval_is_not_current_full_approval(self):
        for flags in (dict(stale=True), dict(denominatorState='PROVISIONAL')):
            states = m.classify(el(processedCount=30, approvedCount=30, **flags))
            self.assertNotIn('APPROVED', states)
        self.assertIn('UNCERTAIN', m.classify(el(processedCount=30, approvedCount=30,
                                                denominatorState='PROVISIONAL')))

    def test_unprocessed_not_confused_with_no_requirement(self):
        self.assertEqual(m.classify(el()), {"UNPROCESSED"})
        s = m.classify(el(negative="NO_REQUIREMENT_PENDING"))
        self.assertTrue({"NO_REQUIREMENT_PENDING", "UNPROCESSED"} <= s)

    def test_processed_vs_approved_and_partial(self):
        self.assertEqual(m.classify(el(processedCount=30)), {"PROCESSED"})
        self.assertEqual(m.classify(el(processedCount=18)), {"PARTIAL"})
        self.assertEqual(m.classify(el(processedCount=30, approvedCount=30)), {"PROCESSED", "APPROVED"})
        self.assertIn("REVIEW_PENDING", m.classify(el(processedCount=30, reviewPending=True)))

    def test_unknown_denominator_and_location(self):
        self.assertEqual(m.classify(el(expectedCount=None, regions=[])),
                         {"UNCERTAIN", "UNPROCESSED", "UNKNOWN_LOCATION"})
        self.assertIn("UNCERTAIN", m.classify(el(processedCount=30, denominatorState="UNFIXED")))

    def test_unparsed_and_flags(self):
        self.assertEqual(m.classify(el(parsed=False, targetType="UNPARSED")), {"UNPARSED"})
        s = m.classify(el(processedCount=30, stale=True, conflict=True, gap=True))
        self.assertTrue({"STALE", "CONFLICT_CANDIDATE", "GAP_CANDIDATE", "PROCESSED"} <= s)

    def test_invalid(self):
        for e in (el(targetType="X"), el(processedCount=31), el(processedCount=5, approvedCount=6)):
            with self.assertRaises(ValueError):
                m.classify(e)

    def test_all_20_types_accepted(self):
        for t in m.TARGET_TYPES:
            m.classify(el(targetType=t))


class AggregateTest(unittest.TestCase):
    def test_pending_or_stale_children_not_resolved(self):
        for flag in (dict(stale=True), dict(reviewPending=True), dict(gap=True)):
            a = m.aggregate(el(processedCount=30), [el(processedCount=30, **flag)])
            self.assertFalse(a["allChildrenResolved"])
        self.assertNotIn("APPROVED", m.classify(el(parsed=False, processedCount=30, approvedCount=30)))
        with self.assertRaises(ValueError):
            m.classify(el(expectedCount=None, processedCount=-1))

    def test_parent_green_does_not_hide_unprocessed_child(self):
        a = m.aggregate(el(processedCount=30), [el(processedCount=30), el(processedCount=0)])
        self.assertFalse(a["allChildrenResolved"])
        self.assertEqual((a["unresolvedChildCount"], a["worstState"]), (1, "UNPROCESSED"))

    def test_resolved_and_no_children(self):
        self.assertTrue(m.aggregate(el(processedCount=30), [el(processedCount=30)])["allChildrenResolved"])
        self.assertFalse(m.aggregate(el(processedCount=30), [])["allChildrenResolved"])


class SnapshotTest(unittest.TestCase):
    def test_mix_rejected(self):
        ok = [dict(layerId="L02", mapSnapshotId="S1", revisionId="R24")]
        self.assertTrue(m.check_snapshot("S1", "R24", ok))
        for bad in (dict(layerId="L03", mapSnapshotId="S0", revisionId="R24"),
                    dict(layerId="L03", mapSnapshotId="S1", revisionId="R23")):
            with self.assertRaises(ValueError):
                m.check_snapshot("S1", "R24", ok + [bad])


class SummaryTest(unittest.TestCase):
    def test_30_18_12(self):
        s = m.summarize_obligations(30, 18, 12)
        self.assertAlmostEqual(s["processedRate"], 0.6)
        self.assertAlmostEqual(s["approvedRate"], 0.4)
        self.assertEqual(s["unprocessedCount"], 12)

    def test_unfixed_has_no_rate_and_bad_input(self):
        self.assertIsNone(m.summarize_obligations(30, 18, 12, "UNFIXED")["processedRate"])
        self.assertIsNone(m.summarize_obligations(0, 0, 0)["processedRate"])
        with self.assertRaises(ValueError):
            m.summarize_obligations(30, 12, 18)


if __name__ == "__main__":
    unittest.main()

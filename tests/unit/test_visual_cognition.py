"""GUI-023 rules (docs not yet reflecting; thresholds are candidates)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import visual_cognition as vc  # noqa: E402


class VisualCognition(unittest.TestCase):
    def test_l0_and_warnings_not_collapsible(self):
        self.assertFalse(vc.collapsible("L0"))
        self.assertFalse(vc.collapsible("L3", has_warning=True))
        self.assertFalse(vc.collapsible("L2", needed_for_decision=True))
        self.assertTrue(vc.collapsible("L3"))
        with self.assertRaises(ValueError):
            vc.collapsible("L9")

    def test_nine_axes_independent(self):
        vals = {a: "not_run" for a in vc.AXES}
        vals["result"] = "fail"
        vals["human_approval"] = "pass"
        out = vc.compose_axes(vals)
        self.assertEqual(len(out), 9)
        self.assertEqual(out["result"]["state"], "fail")
        self.assertEqual(out["execution"]["state"], "not_run")
        bad = dict(vals)
        del bad["checker"]
        with self.assertRaises(ValueError):
            vc.compose_axes(bad)
        with self.assertRaises(ValueError):
            vc.compose_axes({**vals, "extra": "pass"})

    def test_status_not_color_only(self):
        self.assertTrue(vc.has_unique_visual_encoding())
        for s in vc.STATUS_STYLE:
            r = vc.render_status(s)
            self.assertTrue(r["label"] and r["symbol"])
        # AI candidate colour differs from approval (pass) colour
        self.assertNotEqual(vc.STATUS_STYLE["ai_candidate"][2], vc.STATUS_STYLE["pass"][2])

    def test_contrast(self):
        self.assertAlmostEqual(vc.contrast_ratio("#000000", "#ffffff"), 21.0, places=1)
        for s, (_, _, c) in vc.STATUS_STYLE.items():
            self.assertTrue(vc.meets_contrast(c, "#ffffff"), s)
            self.assertTrue(vc.meets_contrast(c, "#ffffff", "non_text"), s)
        self.assertFalse(vc.meets_contrast("#aaaaaa", "#ffffff"))

    def test_density_and_zoom_keep_text_unclipped(self):
        for d in vc.DENSITY_ROW_PX:
            for z in (1.0, *vc.ZOOMS):
                m = vc.row_metrics(d, z)
                self.assertGreaterEqual(m["row_px"], m["line_px"])
        self.assertEqual(vc.row_metrics("default")["row_px"], 32)
        self.assertGreater(vc.row_metrics("compact", 2.0)["row_px"], 28)

    def test_long_ids_distinguishable(self):
        a = "top.u_core.u_fifo_wrapper.u_sync_fifo.mem_array_a"
        b = "top.u_core.u_fifo_wrapper.u_sync_fifo.mem_array_b"
        r = vc.shorten_ids([a, b, "short"], 24)
        self.assertNotEqual(r[0]["display"], r[1]["display"])
        self.assertEqual(r[0]["full"], a)
        self.assertEqual(r[2]["display"], "short")
        self.assertFalse(r[2]["truncated"])

    def test_display_hash_collision_does_not_merge_distinct_ids(self):
        from unittest.mock import patch
        ids = ["abcdefgh-middle-one-uvwxyz", "abcdefgh-middle-two-uvwxyz",
               "abcdefgh-middle-three-uvwxyz"]
        with patch.object(vc, "hash_id", return_value=1):
            labels = vc.shorten_ids(ids + [ids[0]], 12)
        self.assertEqual(len({row["display"] for row in labels}), 3)
        self.assertEqual(labels[0]["display"], labels[3]["display"])

    def test_confusable_chars(self):
        marks = vc.confusable_marks("O0l1I")
        self.assertEqual([m[2] for m in marks],
                         ["LETTER O", "ZERO", "LETTER L", "ONE", "LETTER I"])
        self.assertTrue(vc.east_asian_mixed("FIFO容量"))
        self.assertFalse(vc.east_asian_mixed("FIFO"))

    def test_number_format(self):
        self.assertEqual(vc.format_number(8, 4, radix=10, unit="entry")["display"], "4'd8 entry")
        self.assertEqual(vc.format_number(-1, 4, signed=True, radix=2)["text"], "4'sb1111")
        self.assertEqual(vc.format_number(255, 8, radix=16)["text"], "8'hff")
        with self.assertRaises(ValueError):
            vc.format_number(16, 4)
        with self.assertRaises(ValueError):
            vc.format_number(8, 4, signed=True)

    def test_diff_kinds(self):
        self.assertEqual(vc.classify_diff(None, "x"), "added")
        self.assertEqual(vc.classify_diff("x", None), "removed")
        self.assertEqual(vc.classify_diff("x", "y"), "changed")
        self.assertEqual(vc.classify_diff("x", "x", moved=True), "moved")
        self.assertEqual(vc.classify_diff("x", "y", semantic=True), "semantic")
        self.assertEqual(vc.classify_diff(None, None), "unmapped")
        out = vc.collapse_unchanged(["unchanged"] * 3 + ["changed", "unchanged"])
        self.assertEqual(out, [{"folded": 3}, {"kind": "changed"}, {"folded": 1}])

    def test_relations_limited_to_selection(self):
        rels = [{"from": "a", "to": f"b{i}"} for i in range(10)] + [{"from": "x", "to": "y"}]
        r = vc.visible_relations(rels, "a", limit=8)
        self.assertEqual(len(r["shown"]), 8)
        self.assertEqual(r["hidden"], 2)

    def test_async_insert_keeps_selection(self):
        self.assertEqual(vc.keep_selection_scroll(300, 100, 400, False, 50), 150)
        self.assertEqual(vc.keep_selection_scroll(300, 100, 400, False, 0), 100)


if __name__ == "__main__":
    unittest.main()

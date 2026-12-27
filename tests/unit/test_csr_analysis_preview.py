import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.core.csr_analysis_preview import preview_register, preview_rc_read
from sael.core.csr_model import field_width


def register():
    return dict(snapshotId="S", profileId="P", width=16, old=0xA55A, base=0x1000,
                array=dict(offset=0x20, stride=4, count=3, index=2), fields=[
                    dict(name="lo", lsb=0, msb=7, access="W1C", reset=0),
                    dict(name="hi", lsb=8, msb=15, access="W1S", reset=0)])


class CsrAnalysisPreviewTest(unittest.TestCase):
    def test_lanes_array_and_clear_set(self):
        reg = register()
        events = {"lo": {"sw": dict(accepted=True, data=0xFFFF, byte_enable=1)},
                  "hi": {"sw": dict(accepted=True, data=0x4000, byte_enable=2)}}
        out = preview_register(reg, snapshot_id="S", profile_id="P", events=events)
        self.assertEqual(field_width(reg["fields"][0]), 8)
        self.assertEqual(out["address"]["address"], 0x1028)
        self.assertEqual(out["updates"]["lo"]["next"], 0)
        self.assertEqual(out["updates"]["hi"]["next"], 0xE5)
        self.assertEqual(reg["old"], 0xA55A)

    def test_no_invented_priority_or_scope(self):
        reg = register()
        events = {"lo": {"sw": dict(accepted=True, data=0xFF), "hw": 0xFF, "reset": True}}
        priority = dict(order=["reset", "hw", "sw"], reviewState="candidate", anchorRef="A",
                        snapshotId="S", profileId="P")
        self.assertEqual(preview_register(reg, snapshot_id="S", profile_id="P", events=events,
                                          priority=priority)["updates"]["lo"]["status"], "undefined")
        priority["reviewState"] = "approved"
        self.assertEqual(preview_register(reg, snapshot_id="S", profile_id="P", events=events,
                                          priority=priority)["updates"]["lo"]["next"], 0)
        self.assertEqual(preview_register(reg, snapshot_id="S2", profile_id="P")["status"], "stale")
        priority["profileId"] = "other"
        self.assertEqual(preview_register(reg, snapshot_id="S", profile_id="P", events=events,
                                          priority=priority)["updates"]["lo"]["status"], "undefined")

    def test_gaps_overlap_and_read_timing(self):
        reg = register()
        reg["fields"][1]["msb"] = 14
        out = preview_register(reg, snapshot_id="S", profile_id="P")
        self.assertIn("UNSPECIFIED_BITS", [f["code"] for f in out["findings"]])
        reg["fields"][1]["lsb"] = 7
        self.assertEqual(preview_register(reg, snapshot_id="S", profile_id="P")["status"], "invalid")
        self.assertEqual(preview_rc_read(5)["status"], "unknown")
        self.assertEqual(preview_rc_read(5, "after_sample")["next"], 0)


if __name__ == "__main__":
    unittest.main()

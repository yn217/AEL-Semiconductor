import unittest
from pathlib import Path
from unittest.mock import patch

import model_loader
from serve import BrowseIndex, display_records, excluded_rtl_links


class LinkAvailabilityTest(unittest.TestCase):
    def test_only_direct_implementation_links_outside_profile(self):
        def trace(owner, relation, scope):
            return dict(kind="Trace", relation=relation, scope=scope, **{"from": {"id": owner}})

        records = {
            "A": trace("R1", "implemented_by", ["other"]),
            "B": trace("R1", "implemented_by", ["other", "default"]),
            "C": trace("R2", "verified_by", ["other"]),
            "D": trace("R3", "implemented_by", ["other"]),
        }
        self.assertEqual(excluded_rtl_links(records, "default"), {"R1": 1, "R3": 1})

    def test_profile_reason_survives_bounded_window_without_exposing_link(self):
        model = model_loader.load(Path(__file__).resolve().parents[1] / "examples/sync_fifo")
        trace = next(r for r in model.records.values() if r["kind"] == "Trace"
                     and r["relation"] == "implemented_by")
        other = dict(trace, id="TR-OTHER-PROFILE", scope=["other"])
        with patch.dict(model.profiles, {"other": {}}), patch.dict(model.records, {other["id"]: other}):
            rows = list(display_records(model, compact_reviews=True))
            self.assertNotIn(other["id"], {row["id"] for row in rows})
            requirement = next(row for row in rows if row["id"] == trace["from"]["id"])
            self.assertEqual(requirement["outOfProfileRtlLinkCount"], 1)
            window = BrowseIndex(rows).window(requirement["id"])
            visible = next(row for row in window["records"] if row["id"] == requirement["id"])
            self.assertEqual(visible["outOfProfileRtlLinkCount"], 1)

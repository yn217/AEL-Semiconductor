from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arbitration_exploration import IDS, explore, summary

S, P = "snap1", "default"


def row(rows, cid):
    return next(r for r in rows if r["id"] == cid)


class ArbitrationExplorationTest(unittest.TestCase):
    def test_all_spec_dimensions_listed_unexplored(self):
        rows = explore(S, P)
        self.assertEqual([r["id"] for r in rows], list(IDS))
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(r["state"] == "unexplored" and not r["verified"] for r in rows))
        self.assertEqual(summary(rows)["byState"]["unexplored"], 9)

    def test_na_distinct_from_unexplored(self):
        rows = explore(S, P, {"reset": dict(state="not_applicable", basis="REQ-AWA-007 scope",
                                            snapshotId=S, profileId=P)})
        counts = summary(rows)["byState"]
        self.assertEqual((counts["not_applicable"], counts["unexplored"]), (1, 8))

    def test_na_without_basis_is_unknown(self):
        for basis in (None, "  "):
            rows = explore(S, P, {"lock": dict(state="not_applicable", basis=basis,
                                               snapshotId=S, profileId=P)})
            self.assertEqual(row(rows, "lock")["state"], "unknown")

    def test_snapshot_or_profile_change_is_stale(self):
        entry = dict(state="explored", basis="manual", snapshotId="old", profileId=P)
        self.assertEqual(row(explore(S, P, {"pointer": entry}), "pointer")["state"], "stale")
        entry.update(snapshotId=S, profileId="other")
        self.assertEqual(row(explore(S, P, {"pointer": entry}), "pointer")["state"], "stale")

    def test_obligation_mapping_and_unmapped(self):
        rows = explore(S, P, obligations={"grant_present_x_stall": ["OB-1"]})
        self.assertEqual(row(rows, "grant_present_x_stall")["obligationStatus"], "mapped")
        self.assertEqual(row(rows, "ready")["obligationStatus"], "unmapped")
        self.assertEqual(len(summary(rows)["unmappedObligations"]), 8)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            explore(S, P, {"nope": dict(state="explored")})
        with self.assertRaises(ValueError):
            explore(S, P, {"lock": dict(state="passed")})
        with self.assertRaises(ValueError):
            explore(S, P, obligations={"lock": ["bad id"]})
        with self.assertRaises(ValueError):
            explore(S, P, obligations={"unknown": []})


if __name__ == "__main__":
    unittest.main()

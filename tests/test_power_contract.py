from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import power_contract as pc

S, P = "s" * 64, "prof"


def contract(**extra):
    base = {"snapshotId": S, "profileId": P,
            "domains": [{"id": "D1", "name": "CORE", "states": [
                {"id": "ST1", "supplyStatus": "off", "clockPolicy": "stopped", "resetPolicy": "asserted"},
                {"id": "ST2", "supplyStatus": "on"}]}, {"id": "D2", "states": []}],
            "steps": [{"id": "B", "domain": "D1", "action": "power_off", "after": ["A"]},
                      {"id": "A", "domain": "D1", "action": "isolate"}]}
    base.update(extra)
    return base


class PowerContractTests(unittest.TestCase):
    def test_tables_and_domain_label_with_color(self):
        v = pc.build_view(contract(), S, P)
        self.assertEqual([r["id"] for r in v["sequence"]], ["A", "B"])
        self.assertEqual(v["states"][0]["domainLabel"], "CORE")
        self.assertEqual(v["domains"][1]["label"], "D2")
        self.assertNotEqual(v["domains"][0]["colorIndex"], v["domains"][1]["colorIndex"])

    def test_missing_values_are_unknown_not_filled(self):
        v = pc.build_view(contract(), S, P)
        self.assertEqual(v["states"][1]["clockPolicy"], pc.UNKNOWN)
        self.assertEqual(sum(d["rule"] == "unknown-value" for d in v["diagnostics"]), 2)

    def test_cycle_and_unknown_reference(self):
        c = contract(steps=[{"id": "A", "domain": "D1", "action": "x", "after": ["B"]},
                            {"id": "B", "domain": "D1", "action": "y", "after": ["A", "Z"]}])
        v = pc.build_view(c, S, P)
        self.assertTrue(all(r["orderStatus"] == "cycle" for r in v["sequence"]))
        rules = {d["rule"] for d in v["diagnostics"]}
        self.assertEqual(rules & {"order-cycle", "unknown-reference"}, {"order-cycle", "unknown-reference"})

    def test_unknown_domain_and_missing_action(self):
        v = pc.build_view(contract(steps=[{"id": "A", "domain": "NOPE"}]), S, P)
        row = v["sequence"][0]
        self.assertEqual((row["domainLabel"], row["action"], row["colorIndex"]), ("unknown", "unknown", None))

    def test_version_mismatch_and_stale_evidence(self):
        with self.assertRaises(ValueError):
            pc.build_view(contract(), "t" * 64, P)
        with self.assertRaises(ValueError):
            pc.build_view(contract(), S, "other")
        ev = [{"id": "E1", "snapshotId": S, "profileId": P}, {"id": "E2", "snapshotId": "t" * 64, "profileId": P}]
        v = pc.build_view(contract(evidence=ev), S, P)
        self.assertEqual([e["status"] for e in v["evidence"]], ["current", "stale"])

    def test_not_applicable_is_kept_distinct(self):
        c = contract()
        c["domains"][0]["states"][1]["clockPolicy"] = pc.NOT_APPLICABLE
        v = pc.build_view(c, S, P)
        self.assertEqual(v["states"][1]["clockPolicy"], pc.NOT_APPLICABLE)


if __name__ == "__main__":
    unittest.main()

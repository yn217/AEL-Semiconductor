import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from sael.source.chiplet_instance_loader_380 import load_chiplet_instances, instance_validator
from test_chiplet_contract_model import good


def scoped():
    return [dict(r, instancePath=["top", r["kind"]]) for r in good()]


class ChipletInstanceLoaderTest(unittest.TestCase):
    def test_all_kinds_require_common_instance_and_preserve_it(self):
        records = scoped()
        accepted, problems = load_chiplet_instances(records, snapshot="S1", profile="P1")
        self.assertEqual(problems, [])
        self.assertEqual(accepted, records)
        for record in records:
            missing = {k: v for k, v in record.items() if k != "instancePath"}
            self.assertFalse(instance_validator().is_valid(missing))
            for path in ([], [""], "top", [1]):
                self.assertFalse(instance_validator().is_valid(dict(record, instancePath=path)))

    def test_stale_duplicate_and_reference_errors_are_retained(self):
        records = scoped()
        records[3]["laneRefs"] = ["LANE-MISSING"]
        records.append(copy.deepcopy(records[0]))
        accepted, problems = load_chiplet_instances(records, snapshot="S1", profile="P1")
        self.assertEqual(len(accepted), 4)
        self.assertEqual({p["code"] for p in problems}, {"duplicate", "unresolved"})
        accepted, problems = load_chiplet_instances(records, snapshot="S2", profile="P1")
        self.assertEqual(accepted, [])
        self.assertEqual({p["code"] for p in problems}, {"stale"})
        accepted, problems = load_chiplet_instances(scoped(), snapshot="S1", profile="P2")
        self.assertEqual(accepted, [])
        self.assertEqual({p["code"] for p in problems}, {"stale"})

    def test_invalid_fact_still_rejected(self):
        records = scoped()
        records[1]["width"] = dict(status="specified", value=0)
        _, problems = load_chiplet_instances(records, snapshot="S1", profile="P1")
        self.assertIn("schema", {p["code"] for p in problems})


if __name__ == "__main__":
    unittest.main()

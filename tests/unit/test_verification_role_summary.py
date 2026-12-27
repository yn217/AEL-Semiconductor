import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.verification import verification_source_inventory as inventory


class RoleSummaryTest(unittest.TestCase):
    def test_explicit_roles_and_review_states_remain_separate(self):
        records = {}
        for tid, role, checkpoint, state in (
            ("T1", "driver", "CP1", "approved"),
            ("T2", "DRIVER", "CP1", "proposed"),
            ("T3", "MONITOR", "CP1", "stale"),
            ("T4", "UNKNOWN", "CP1", "approved"),
            ("T5", "DRIVER", None, "approved"),
        ):
            records[tid] = {"id": tid, "role": role, "from": {"fieldId": checkpoint}, "state": state}
        model = SimpleNamespace(records=records)
        index = inventory.InventoryIndex({"VP": list(records)})
        with patch.object(inventory.reviews, "describe", side_effect=lambda _, t, **kw: {"reviewState": t["state"]}) as describe:
            summary = inventory.role_summary(model, index, "VP")
            self.assertEqual(summary, {"CP1": {"DRIVER": {"approved": 1, "candidate": 1},
                                              "MONITOR": {"stale": 1}}})
            self.assertIs(inventory.role_summary(model, index, "VP"), summary)
            self.assertEqual(describe.call_count, 3)


if __name__ == "__main__":
    unittest.main()

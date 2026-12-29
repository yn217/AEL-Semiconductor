import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.verification import verification_source_inventory as inventory


class RoleSummaryTest(unittest.TestCase):
    def test_checkpoint_pages_share_sorted_order_with_coverage(self):
        ids = [f"CP{i:02}" for i in range(21)]
        pattern = dict(kind="VerificationPattern", profiles=["p"],
                       expected=[dict(id=k, obligationRefs=["a", "b"]) for k in reversed(ids)])
        model = SimpleNamespace(profile="p", records={"VP": pattern})
        index = inventory.InventoryIndex({})
        pages = [inventory.checkpoint_page(model, index, "VP", "a", i) for i in (0, 10, 20)]
        self.assertEqual([p["next"] for p in pages], [10, 20, None])
        self.assertEqual([k for p in pages for k in p["items"]], ids)
        with self.assertRaises(ValueError):
            inventory.checkpoint_page(model, index, "VP", "unknown")

    def test_role_filter_pages_only_matching_checkpoint_and_role(self):
        records = {f"T{i:03}": dict(id=f"T{i:03}", relation="realized_by", role="DRIVER" if i<60 else "MONITOR",
                   **{"from": dict(fieldId="CP1"), "to": dict(id="A"), "anchors": []})
                   for i in range(65)}
        records["VP"] = dict(kind="VerificationPattern", expected=[dict(id="CP1"), dict(id="CP2")])
        model = SimpleNamespace(records=records, profile="p")
        index = inventory.InventoryIndex({"VP": sorted(k for k in records if k!="VP")})
        with (patch.object(inventory.model_loader, "profiles", return_value=["p"]),
              patch.object(inventory, "role_summary", return_value={})):
            first = inventory.page(model, index, "VP", checkpoint="CP1", role="DRIVER")
            last = inventory.page(model, index, "VP", 50, "CP1", "DRIVER")
            self.assertEqual((first["total"], first["next"], len(last["items"])), (60, 50, 10))
            self.assertEqual(inventory.page(model, index, "VP", checkpoint="CP2", role="DRIVER")["total"], 0)
            with self.assertRaises(ValueError):
                inventory.page(model, index, "VP", checkpoint="CP1", role="UNKNOWN")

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

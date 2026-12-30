import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from sael.review import spec_review_store as store


def fixture(root):
    import source_index
    path = Path(root) / "spec.md"
    path.write_text("x\n" * 65, encoding="utf8")
    records = {"ART": {"kind": "Artifact", "artifactKind": "spec", "path": "spec.md"}}
    spans = {}
    requirements = []
    for i in range(65):
        anchor = f"A{i:02}"
        records[anchor] = {"kind": "Anchor", "artifact": "ART"}
        spans[anchor] = dict(startLine=i+1, startColumn=1, endLine=i+1, endColumn=2)
        r = dict(kind="Requirement", id=f"R{i:02}", title=f"Requirement {i}",
                 applicability={"profiles": ["default"]}, sourceAnchors=[anchor],
                 priority="P0" if i == 64 else "P2")
        records[r["id"]] = r
        requirements.append(r)
    return SimpleNamespace(root=Path(root), records=records, anchor_spans=spans,
                           resolved=set(spans), sources={"ART": source_index.open_source(path)}, by_kind={"Requirement": requirements},
                           snapshot_id="S1", profile="default")


def approve(model, ob):
    return store.write(model, dict(snapshotId=model.snapshot_id, profileId=model.profile,
        targetId=ob["targetId"], targetDigest=ob["targetDigest"], kind=ob["reviewKind"],
        version=ob["version"], action="approve", reason="", approvedScope=[ob["reviewKind"]],
        key=str(uuid.uuid4()), confirmed=True), "test")


class QueueStoreTest(unittest.TestCase):
    def test_concurrent_base_queue_builds_once(self):
        with tempfile.TemporaryDirectory() as root:
            model = fixture(root)
            barrier = Barrier(4)
            def load():
                barrier.wait(timeout=5)
                return store.base_queue(model, "source_quality")
            with patch.object(store, "obligation", wraps=store.obligation) as build:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: load(), range(4)))
            self.assertEqual(build.call_count, 65)
            self.assertTrue(all(result is results[0] for result in results))

    def test_changed_source_cannot_be_approved(self):
        with tempfile.TemporaryDirectory() as root:
            model = fixture(root)
            ob = store.page(model, "source_quality")["items"][0]["obligation"]
            (Path(root) / "spec.md").write_text("changed source\n", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "Source changed"):
                approve(model, ob)
            self.assertEqual(store.page(model, "source_quality")["summary"]["counts"]["approved"], 0)

    def test_frozen_membership_order_and_live_counts(self):
        with tempfile.TemporaryDirectory() as root:
            m = fixture(root)
            args = dict(order="priority", state="pending")
            first = store.page(m, "source_quality", **args)
            self.assertEqual(first["items"][0]["obligation"]["targetId"], "R64")
            approve(m, first["items"][0]["obligation"])
            repeated = store.page(m, "source_quality", queue_id=first["queueId"], **args)
            self.assertEqual(repeated["total"], 65)
            self.assertEqual(repeated["items"][0]["obligation"]["state"], "approved")
            self.assertEqual(repeated["summary"]["counts"]["approved"], 1)
            tail = store.page(m, "source_quality", 50, queue_id=first["queueId"], **args)
            self.assertEqual(len(tail["items"]), 15)
            self.assertIsNone(tail["next"])
            fresh = store.page(m, "source_quality", **args)
            self.assertEqual(fresh["total"], 64)
            self.assertTrue(fresh["summary"]["provisionalDenominator"])
            with self.assertRaisesRegex(ValueError, "Queue changed or expired"):
                store.page(m, "source_quality", queue_id=first["queueId"], state="approved", order="priority")
            m.snapshot_id = "S2"
            with self.assertRaisesRegex(ValueError, "Queue changed or expired"):
                store.page(m, "source_quality", queue_id=first["queueId"], **args)
            expired = store.page(m, "source_quality", state="expired")
            self.assertEqual(expired["total"], 1)
            self.assertEqual(expired["items"][0]["obligation"]["previousSnapshotId"], "S1")
            self.assertEqual(expired["summary"]["counts"]["approved"], 0)

    def test_source_order_filters_and_validation(self):
        with tempfile.TemporaryDirectory() as root:
            m = fixture(root)
            page = store.page(m, "condition", priority="P2")
            self.assertEqual(page["total"], 64)
            self.assertEqual(page["items"][0]["obligation"]["targetId"], "R00")
            self.assertEqual(page["summary"]["denominator"], 65)
            for args in (dict(order="bad"), dict(state="bad"), dict(priority="P9"), dict(queue_id="bad")):
                with self.assertRaises(ValueError):
                    store.page(m, "condition", **args)

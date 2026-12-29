"""EXP-AT-02 / EXP-D02: the unprocessed SourceUnit queue survives a stop at 50 and a stale cursor is refused."""
import sys
import unittest
import hashlib
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import source_inventory as si
import source_queue as sq


def inventory(paragraphs, text="段落"):
    lines = []
    for n in range(paragraphs):
        lines += ["%s%d" % (text, n), ""]
    return si.build("ART-Q", lines, [])


def ok(item):
    return "proposed"


class Queue(unittest.TestCase):
    def test_streamed_queue_preserves_cursor_digest_without_materializing(self):
        inv = inventory(120)
        items = sq._items(inv['units'], ['Z'])
        expected = hashlib.sha256((inv['inventoryDigest'] + '\n' + '\n'.join(
            item['id'] + ':' + item['disposition'] for item in items)).encode()).hexdigest()
        with patch.object(sq, '_items', side_effect=AssertionError('materialized queue')):
            first = sq.run(inv, ok, unavailable=['Z'])
            second = sq.run(inv, ok, cursor=first['nextCursor'], unavailable=['Z'])
        self.assertEqual(first['queueDigest'], expected)
        self.assertEqual(second['start'], 50)

    def test_120_units_stop_at_50_and_70_remain_then_resume(self):
        inv = inventory(120)
        first = sq.run(inv, ok)
        self.assertEqual((first["total"], len(first["results"]), first["remaining"]), (120, 50, 70))
        self.assertFalse(first["enumerationComplete"])
        second = sq.run(inv, ok, cursor=first["nextCursor"])
        self.assertEqual((second["start"], second["remaining"]), (50, 20))
        third = sq.run(inv, ok, cursor=second["nextCursor"])
        self.assertEqual((third["remaining"], third["nextCursor"], third["enumerationComplete"]), (0, None, True))
        ids = [r["id"] for run in (first, second, third) for r in run["results"]]
        self.assertEqual(len(set(ids)), 120)

    def test_covered_units_are_not_queued(self):
        lines = ["a", "", "b", ""]
        anchor = [("ANC-1", dict(startLine=1, startColumn=1, endLine=1, endColumn=2))]
        inv = si.build("ART-Q", lines, anchor)
        self.assertEqual(sq.run(inv, ok)["total"], 1)

    def test_anchored_but_unanalysed_image_remains_in_queue(self):
        lines = ['![波形](wave.png)']
        anchor = [('ANC-1', dict(startLine=1, startColumn=1, endLine=1, endColumn=len(lines[0])+1))]
        inv = si.build('ART-Q', lines, anchor)
        self.assertEqual(inv['units'][0]['disposition'], 'extracted')
        self.assertTrue(inv['units'][0]['diagnostics'])
        run = sq.run(inv, lambda item: ('blocked', 'image_unanalysed'))
        self.assertEqual(run['total'], 1)
        self.assertFalse(sq.completion(inv, run['results'])['evaluationComplete'])

    def test_blocked_and_failed_are_kept_and_never_count_as_evaluated(self):
        inv = inventory(4)
        seen = []

        def handler(item):
            seen.append(item["id"])
            if len(seen) == 1:
                return "blocked", "reference_not_fetched"
            if len(seen) == 2:
                raise RuntimeError("boom")
            if len(seen) == 3:
                return "garbage"
            return "needs_review"
        run = sq.run(inv, handler)
        self.assertEqual([r["status"] for r in run["results"]], ["blocked", "failed", "failed", "needs_review"])
        self.assertEqual(run["results"][0]["reason"], "reference_not_fetched")
        done = sq.completion(inv, run["results"])
        self.assertTrue(done["enumerationComplete"])
        self.assertFalse(done["evaluationComplete"])
        self.assertEqual((len(done["blocked"]), len(done["failed"])), (1, 2))

    def test_retry_result_replaces_and_evaluation_completes_only_when_all_evaluated(self):
        inv = inventory(2)
        first = sq.run(inv, lambda item: "blocked")
        retry = sq.run(inv, ok)
        self.assertFalse(sq.completion(inv, first["results"])["evaluationComplete"])
        self.assertTrue(sq.completion(inv, first["results"] + retry["results"])["evaluationComplete"])

    def test_partial_run_is_not_complete(self):
        inv = inventory(3)
        run = sq.run(inv, ok, budget=2)
        done = sq.completion(inv, run["results"])
        self.assertEqual(len(done["unhandled"]), 1)
        self.assertFalse(done["enumerationComplete"] or done["evaluationComplete"])

    def test_unavailable_artifacts_are_blocked_queue_items(self):
        inv = inventory(1)
        run = sq.run(inv, lambda item: "blocked" if item["kind"] == "artifact" else "proposed", unavailable=["ART-GONE"])
        self.assertEqual(run["total"], 2)
        self.assertEqual([(r["id"], r["status"]) for r in run["results"] if r["kind"] == "artifact"],
                         [("ART-GONE", "blocked")])
        done = sq.completion(inv, run["results"], unavailable=["ART-GONE"])
        self.assertFalse(done["evaluationComplete"])

    def test_empty_inventory_is_never_evaluation_complete(self):
        inv = si.build("ART-Q", [], [])
        self.assertFalse(sq.completion(inv, [])["evaluationComplete"])

    def test_cursor_from_changed_inventory_is_rejected(self):
        old = sq.run(inventory(60), ok)
        with self.assertRaises(sq.StaleCursor):
            sq.run(inventory(60, text="変更"), ok, cursor=old["nextCursor"])
        with self.assertRaises(sq.StaleCursor):
            sq.run(inventory(61), ok, cursor=old["nextCursor"])

    def test_malformed_and_out_of_range_cursors_and_budgets_are_rejected(self):
        inv = inventory(3)
        digest = sq.run(inv, ok)["queueDigest"]
        for cursor in ("x", "-1.abc", "1", "٣." + digest[:16], "99." + digest[:16], 5):
            with self.assertRaises(ValueError, msg=cursor):
                sq.run(inv, ok, cursor=cursor)
        for budget in (0, -1, True, "5"):
            with self.assertRaises(ValueError):
                sq.run(inv, ok, budget=budget)

    def test_results_outside_the_queue_are_rejected(self):
        with self.assertRaises(ValueError):
            sq.completion(inventory(1), [dict(id="nope", status="proposed")])


if __name__ == "__main__":
    unittest.main()

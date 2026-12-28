"""Fixed EXT-113 timeline controls using the existing lifecycle ledger."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from candidates.transaction_lifecycle_view import timeline

FIXTURE = json.loads((ROOT / "tests/contracts/transaction-lifecycle-view-candidate-cases.json").read_text("utf8"))


def events():
    result = []
    for row in FIXTURE["events"]:
        key = dict(FIXTURE["key"])
        if "ordinal" in row:
            key["acceptOrdinal"] = row["ordinal"]
        event = {k: v for k, v in row.items() if k != "ordinal"}
        event.update(key=key, origin=row.get("origin", "observed"))
        result.append(event)
    return result


class TransactionLifecycleViewCandidateTest(unittest.TestCase):
    def test_read_api_preserves_origins_and_snapshot(self):
        from types import SimpleNamespace
        from sael.server.api_read import View
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="p", diagnostics=[])
        view.snapshot = "s"
        view.key = b"test"
        query = dict(profile="p", snapshot="s", records=json.dumps(events()))
        status, result = view.get("/api/v1/transaction-lifecycle", query)
        self.assertEqual(status, 200)
        self.assertEqual({t["origin"] for t in result["data"]["transactions"]}, {"observed", "expected"})
        self.assertFalse(result["data"]["behaviorVerified"])
        self.assertEqual(view.get("/api/v1/transaction-lifecycle", dict(query, snapshot="old"))[0], 409)

    def test_markers_keep_identity_and_origin(self):
        inputs = events()
        before = deepcopy(inputs)
        result = timeline(inputs)
        groups = {(t["origin"], t["transactionKey"][-1]): t for t in result["transactions"]}
        first = groups["observed", 1]
        self.assertEqual([(m["eventId"], m["stage"]) for m in first["markers"]],
                         [("q1", "pre_accept"), ("a1", "accepted"), ("s1", "holding"),
                          ("c1", "terminal"), ("r1", "released")])
        self.assertEqual(first["state"], "success")
        second = groups["observed", 2]
        self.assertEqual([(m["eventId"], m["stage"]) for m in second["markers"]],
                         [("a2", "accepted"), ("x2", "cancelled"), ("r2", "released")])
        self.assertEqual(second["state"], "aborted")
        unbound = [t for t in result["transactions"] if t["markers"][0]["eventId"] == "q_unbound"]
        self.assertEqual([t["state"] for t in unbound], ["pre_accept"])
        self.assertEqual(groups["expected", 1]["state"], "accepted")
        self.assertFalse(result["behaviorVerified"])
        self.assertEqual(inputs, before)

    def test_equal_or_missing_order_does_not_infer_sequence(self):
        inputs = events()[1:5]
        inputs[0]["order"] = inputs[1]["order"]
        del inputs[2]["order"]
        transaction = timeline(inputs)["transactions"][0]
        self.assertEqual(transaction["state"], "unknown")
        self.assertFalse(transaction["orderComplete"])
        self.assertFalse(any(f["status"] == "fail" for f in transaction["findings"]))

    def test_unaccepted_requests_with_same_key_stay_separate(self):
        inputs = events()
        first = next(e for e in inputs if e["id"] == "q_unbound")
        second = dict(first, id="q_unbound2")
        result = timeline([first, second])
        requests = result["transactions"]
        self.assertEqual(len(requests), 2)
        self.assertEqual(sorted(m["eventId"] for t in requests for m in t["markers"]), ["q_unbound", "q_unbound2"])
        self.assertTrue(all(len(t["markers"]) == 1 for t in requests))

    def test_duplicate_ids_and_invalid_release_are_not_merged(self):
        inputs = events()
        result = timeline([inputs[1], dict(inputs[1]), inputs[4]])
        self.assertEqual(len(result["invalidEvents"]), 2)
        self.assertTrue(all("duplicate_event_id" in e["codes"] for e in result["invalidEvents"]))
        findings = result["transactions"][0]["findings"]
        self.assertIn("event_without_accept", [f["obligationRef"] for f in findings])
        self.assertIn("release_before_terminal", [f["obligationRef"] for f in findings])


if __name__ == "__main__":
    unittest.main()

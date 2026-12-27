import unittest
from sael.analysis.operation_history import normalize
from sael.analysis.history_timeline_candidate import HistoryTimeline, timeline


class TimelineTests(unittest.TestCase):
    def test_legacy_unknown_and_bound_cursor(self):
        history = dict(events=[normalize(dict(eventId=str(i), action=action, targetRefs=["R"],
                       expectedRevision=str(i))) for i, action in
                       enumerate(["SPEC.edit", "future.action", "SPEC.remove"])],
                       diagnostics=[dict(code="invalid_json")])
        first = timeline(history, size=1)
        second = timeline(history, cursor=first["next"], size=2)
        self.assertEqual(second["events"][0]["category"], "UNKNOWN")
        self.assertTrue(second["events"][0]["legacy"])
        self.assertIsNone(second["next"])
        self.assertEqual(first["diagnostics"][0]["code"], "invalid_json")
        with self.assertRaises(ValueError):
            timeline(history, cursor=first["next"], category="SPEC")
        history["events"].pop()
        with self.assertRaises(ValueError):
            timeline(history, cursor=first["next"])

    def test_target_and_outcome_preserved(self):
        history = dict(events=[normalize(dict(action="RTL.observe", outcome="failed",
                       targetRefs=["M"], resultRevision="v2"))], diagnostics=[])
        view = timeline(history, target="M")
        self.assertFalse(view["events"][0]["replayInput"])
        self.assertEqual(view["events"][0]["version"]["resultRevision"], "v2")
        self.assertEqual(timeline(history, target="other")["total"], 0)

    def test_index_owns_snapshot_and_combines_filters(self):
        history = dict(events=[normalize(dict(action=a, targetRefs=[t]))
                              for a, t in [("SPEC.edit", "A"), ("RTL.edit", "A"),
                                           ("SPEC.edit", "B")]], diagnostics=[])
        index = HistoryTimeline(history)
        history["events"].clear()
        page = index.page(category="SPEC", target="A")
        self.assertEqual(page["total"], 1)
        page["events"][0]["category"] = "changed"
        self.assertEqual(index.page(category="SPEC", target="A")["events"][0]["category"], "SPEC")

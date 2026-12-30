import unittest
from types import SimpleNamespace

from sael.server.api_read import View


class ReviewStateProjectionTests(unittest.TestCase):
    def test_reproposal_is_distinct_from_new_candidate_and_stale(self):
        view = View.__new__(View)
        view.reviewed = {"T"}
        view.model = SimpleNamespace(reviews={"T": {"decision": "proposed", "reproposalOf": "R"}},
                                     valid_traces={"T"})
        self.assertEqual(view._state({"id": "T"}), "reproposed")
        self.assertEqual(view._state({"id": "N"}), "proposed")
        view.model.valid_traces.clear()
        self.assertEqual(view._state({"id": "T"}), "stale")

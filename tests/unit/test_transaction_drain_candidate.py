from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from candidates.transaction_drain import drain_view


def event(kind, terminal=None):
    e = dict(id=kind, kind=kind, origin="observed", order={"accept": 1, "abort": 2, "complete": 2, "release": 3}[kind],
             key=dict(instanceRef="I", channel="C", identityScope="7", epoch=0, acceptOrdinal=1))
    if terminal:
        e["terminalKind"] = terminal
    return e


class DrainCandidateTest(unittest.TestCase):
    def test_pending_aborted_and_released_are_distinct(self):
        accepted = event("accept")
        self.assertEqual(drain_view([accepted], window_closed=True, drain_required=True)["status"], "fail")
        abort = event("abort", "aborted")
        view = drain_view([accepted, abort], window_closed=True, drain_required=True)
        self.assertTrue(view["aborted"] and view["unreleased"])
        view = drain_view([accepted, abort, event("release")], window_closed=True, drain_required=True)
        self.assertEqual(view["status"], "aborted")
        self.assertTrue(view["aborted"])
        self.assertEqual(drain_view([accepted], window_closed=True, drain_required=False)["status"], "not_applicable")

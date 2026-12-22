import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from external_integration import SyncSession, check_capability, may_auto_follow, resolve_ids

M = {"selectionKinds": ["instance", "net"]}
REF = {"toolId": "t", "artifactId": "a", "revisionDigest": "d1", "profileId": "p1"}


def msg(**kw):
    m = {"messageId": "m1", "correlationToken": "c1", "snapshotId": "s1", "profileId": "p1", "artifactRef": REF,
         "selectionKind": "instance", "selectionPayload": {"elementId": "e1"}, "cause": "user"}
    m.update(kw)
    return m


def sess():
    s = SyncSession("s1", "p1", "d1", M)
    s.follow = s.mapping_approved = True
    return s


class T(unittest.TestCase):
    def test_capability(self):
        self.assertEqual(check_capability(M, "instance"), "resolved")
        self.assertEqual(check_capability(M, "port"), "unsupported")
        self.assertEqual(check_capability(M, "weird"), "unsupported")
        self.assertEqual(check_capability(None, "net"), "unsupported")

    def test_resolve_states(self):
        self.assertEqual(resolve_ids(REF, "s1", "p1", "d1", {"e": ["x"]}, "e")["state"], "resolved")
        self.assertEqual(resolve_ids(REF, "s1", "p1", "d1", {"e": ["x", "y"]}, "e")["state"], "ambiguous")
        self.assertEqual(resolve_ids(REF, "s1", "p1", "d1", {}, "e")["state"], "missing")
        self.assertEqual(resolve_ids(REF, "s1", "p1", "d2", {"e": ["x"]}, "e")["state"], "stale")
        self.assertEqual(resolve_ids(REF, "s1", "p2", "d1", {"e": ["x"]}, "e")["state"], "stale")

    def test_follow_conditions(self):
        a = (True, "s1", "p1", REF, "s1", "p1", "d1", True)
        self.assertTrue(may_auto_follow(*a))
        for i, v in [(0, False), (1, "s2"), (2, "p2"), (6, "d9"), (7, False)]:
            b = list(a)
            b[i] = v
            self.assertFalse(may_auto_follow(*b), i)

    def test_flow_and_follow(self):
        s = sess()
        r = s.on_message(msg(), {"e1": ["L1"]})
        self.assertEqual(r["state"], "resolved")
        self.assertEqual(s.overlay["target"], "L1")
        self.assertFalse(r["fire"])
        s2 = sess()
        s2.follow = False
        r = s2.on_message(msg(), {"e1": ["L1"]})
        self.assertIsNone(s2.overlay)
        self.assertTrue(r["needsUserAction"])

    def test_ambiguous_list_then_choice(self):
        s = sess()
        r = s.on_message(msg(), {"e1": ["A", "B"]})
        self.assertEqual((r["state"], r["candidates"]), ("ambiguous", ["A", "B"]))
        self.assertIsNone(s.overlay)
        self.assertEqual(s.choose_candidate("B")["target"], "B")

    def test_unsupported_stale(self):
        s = sess()
        self.assertEqual(s.on_message(msg(selectionKind="port"), {})["state"], "unsupported")
        self.assertEqual(s.on_message(msg(messageId="m2", snapshotId="s0"), {"e1": ["L"]})["state"], "stale")

    def test_no_refire(self):
        s = sess()
        s.request_selection("c1")
        r = s.on_message(msg(cause="programmatic"), {"e1": ["L1"]}, request_epoch=0)
        self.assertFalse(r["fire"])
        r = s.on_message(msg(), {"e1": ["L1"]})
        self.assertEqual(r["state"], "ignored")
        r = s.on_message(msg(messageId="m3", correlationToken="zz", cause="programmatic"), {"e1": ["L1"]})
        self.assertEqual(r["reason"], "programmatic")

    def test_discard_if_selection_changed(self):
        s = sess()
        _, ep = s.request_selection("c1")
        s.local_selection_changed()
        r = s.on_message(msg(), {"e1": ["L1"]}, request_epoch=ep)
        self.assertEqual(r["state"], "discarded")
        self.assertIsNone(s.overlay)

    def test_offline_keeps_overlay(self):
        s = sess()
        s.on_message(msg(), {"e1": ["L1"]})
        s.disconnect()
        r = s.on_message(msg(messageId="m9"), {"e1": ["L2"]})
        self.assertEqual(r["state"], "offline")
        self.assertEqual(s.overlay["target"], "L1")
        st = s.status()
        self.assertTrue(st["viewerUsable"])
        self.assertEqual(st["state"], "offline")


if __name__ == "__main__":
    unittest.main()

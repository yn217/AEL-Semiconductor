import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import external_integration as ei
from tools.launchers import sael_mcp
from external_integration import SyncSession, check_capability, may_auto_follow, resolve_ids, artifact_version_matches

ROOT = Path(__file__).resolve().parents[2]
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
    def test_missing_artifact_identity_never_matches(self):
        self.assertFalse(artifact_version_matches({}, None, None))
        self.assertFalse(artifact_version_matches({'profileId': 'p', 'revisionDigest': ''}, 'p', ''))
        self.assertTrue(artifact_version_matches({'profileId': 'p', 'revisionDigest': 'd'}, 'p', 'd'))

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

    def test_discard_uses_epoch_recorded_at_request(self):
        s = sess()
        s.request_selection("c1")
        s.local_selection_changed()
        r = s.on_message(msg(), {"e1": ["L1"]})
        self.assertEqual((r["state"], r["reason"]), ("discarded", "selection_changed"))
        self.assertIsNone(s.overlay)

    def test_reflected_token_is_noop_under_new_message_id(self):
        s = sess()
        s.request_selection("c1")
        self.assertEqual(s.on_message(msg(), {"e1": ["L1"]})["state"], "resolved")
        again = s.on_message(msg(messageId="m2"), {"e1": ["L2"]})
        self.assertEqual((again["state"], again["reason"]), ("ignored", "reflected"))
        self.assertEqual(s.overlay["target"], "L1")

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

    def test_echo_response_follows_same_conditions(self):
        s = sess()
        s.request_selection("c1")
        s.mapping_approved = False
        r = s.on_message(msg(), {"e1": ["L1"]})
        self.assertIsNone(s.overlay)
        self.assertTrue(r["needsUserAction"])
        s2 = sess()
        s2.request_selection("c1")
        s2.follow = False
        s2.on_message(msg(), {"e1": ["L1"]})
        self.assertIsNone(s2.overlay)


CUR = dict(snapshotId="S1", profileId="P1", artifactDigest="d1")


def sel_msg(**kw):
    base = dict(selectionKind="instance", snapshotId="S1", profileId="P1",
                artifactRef=dict(revisionDigest="d1"), selectionPayload=dict(elementId="u0"))
    base.update(kw)
    return base


class SelectionTests(unittest.TestCase):
    def test_resolved_missing_ambiguous(self):
        els = {"u0": ["top/a"], "dup": ["top/a", "top/b"]}
        self.assertEqual(ei.resolve_selection(sel_msg(), CUR, els), ("resolved", ["top/a"]))
        self.assertEqual(ei.resolve_selection(sel_msg(selectionPayload=dict(elementId="zz")), CUR, els)[0], "missing")
        self.assertEqual(ei.resolve_selection(sel_msg(selectionPayload=dict(elementId="dup")), CUR, els),
                         ("ambiguous", ["top/a", "top/b"]))
        self.assertEqual(ei.resolve_selection(sel_msg(selectionPayload=dict(elementId="dup", path="top/b")), CUR, els),
                         ("resolved", ["top/b"]))
        self.assertEqual(ei.resolve_selection(sel_msg(selectionPayload=dict(elementId="dup", path="x")), CUR, els)[0], "missing")

    def test_unsupported_and_stale(self):
        self.assertEqual(ei.resolve_selection(sel_msg(selectionKind="wire"), CUR, {})[0], "unsupported")
        self.assertEqual(ei.resolve_selection(sel_msg(artifactRef=dict(revisionDigest="old")), CUR, {"u0": ["p"]})[0], "stale")
        self.assertEqual(ei.resolve_selection(sel_msg(snapshotId="S0"), CUR, {"u0": ["p"]})[0], "stale")
        self.assertEqual(ei.resolve_selection(sel_msg(profileId="P2"), CUR, {"u0": ["p"]})[0], "stale")

    def test_overlay_is_separate_and_no_invented_elements(self):
        base = "<svg/>"
        before = ei.digest(base)
        ov = ei.make_overlay(base, ["u0", "ghost"], {"u0"})
        self.assertEqual(ov["highlights"], ["u0"])
        self.assertEqual(ov["unsupported"], ["ghost"])
        self.assertEqual(ov["baseDigest"], before)

    def test_reveal_requires_approved_mapping_and_follow(self):
        m = sel_msg(artifactRef=dict(revisionDigest="d1", profileId="P1"))
        manifest = dict(selectionKinds=["instance"])
        mapping = {"u0": "T1"}
        self.assertTrue(ei.resolve_selection(m, dict(CUR, mappingApproved=True), manifest, mapping, True)["autoReveal"])
        self.assertFalse(ei.resolve_selection(m, dict(CUR), manifest, mapping, True)["autoReveal"])
        self.assertFalse(ei.resolve_selection(m, dict(CUR, mappingApproved=True), manifest, mapping, False)["autoReveal"])


class TimingTests(unittest.TestCase):
    def test_refs(self):
        a = dict(signalId="s", series="expected", domainRef="clkA", localEdge=3)
        b = dict(signalId="s", series="observed", domainRef="clkA", localEdge=3)
        c = dict(signalId="s", series="observed", domainRef="clkB", localEdge=3)
        d = dict(signalId="s", series="observed", tick=10, unit="ns")
        self.assertTrue(ei.same_axis(a, b))
        self.assertIsNone(ei.same_axis(a, c))
        self.assertIsNone(ei.same_axis(a, d))

    def test_invalid_refs(self):
        for bad in (None, {}, dict(signalId="s", series="x", tick=1, unit="ns"),
                    dict(signalId="s", series="expected", localEdge=1),
                    dict(signalId="s", series="expected", tick=1),
                    dict(signalId="s", series="expected", tick=True, unit="ns"),
                    dict(signalId="s", series="expected")):
            with self.assertRaises(ValueError):
                ei.time_ref(bad)


class McpReadOnlyTests(unittest.TestCase):
    def test_manifest_rules(self):
        self.assertEqual(ei.check_manifest(dict(writeCapabilities=[])), [])
        self.assertEqual(ei.check_manifest(dict(writeCapabilities=["draft"])), [])
        self.assertTrue(ei.check_manifest(dict(writeCapabilities=["spec"])))
        self.assertTrue(ei.check_manifest({}))

    def test_all_tools_read_only(self):
        proc = subprocess.run([sys.executable, "tools/launchers/sael_mcp.py", "--project", "examples/sync_fifo"], cwd=ROOT,
            input=json.dumps(dict(jsonrpc="2.0", id=1, method="tools/list")) + "\n",
            text=True, capture_output=True, timeout=30, check=True)
        tools = json.loads(proc.stdout)["result"]["tools"]
        self.assertEqual(ei.check_tools(tools), [])
        self.assertEqual(ei.check_tools([dict(name="w")]), ["w"])

    def test_write_tool_rejected(self):
        self.assertFalse([n for n in sael_mcp.TOOLS if n.startswith(("write", "set", "update", "delete"))])
        proc = subprocess.run([sys.executable, "tools/launchers/sael_mcp.py", "--project", "examples/sync_fifo"], cwd=ROOT,
            input=json.dumps(dict(jsonrpc="2.0", id=1, method="tools/call",
                                  params=dict(name="write_record", arguments={}))) + "\n",
            text=True, capture_output=True, timeout=30, check=True)
        self.assertTrue(json.loads(proc.stdout)["result"]["isError"])


if __name__ == "__main__":
    unittest.main()

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import external_integration as ei
import sael_mcp

CUR = dict(snapshotId="S1", profileId="P1", artifactDigest="d1")


def msg(**kw):
    base = dict(selectionKind="instance", snapshotId="S1", profileId="P1",
                artifactRef=dict(revisionDigest="d1"), selectionPayload=dict(elementId="u0"))
    base.update(kw)
    return base


class SelectionTests(unittest.TestCase):
    def test_resolved_missing_ambiguous(self):
        els = {"u0": ["top/a"], "dup": ["top/a", "top/b"]}
        self.assertEqual(ei.resolve_selection(msg(), CUR, els), ("resolved", ["top/a"]))
        self.assertEqual(ei.resolve_selection(msg(selectionPayload=dict(elementId="zz")), CUR, els)[0], "missing")
        self.assertEqual(ei.resolve_selection(msg(selectionPayload=dict(elementId="dup")), CUR, els),
                         ("ambiguous", ["top/a", "top/b"]))
        self.assertEqual(ei.resolve_selection(msg(selectionPayload=dict(elementId="dup", path="top/b")), CUR, els),
                         ("resolved", ["top/b"]))
        self.assertEqual(ei.resolve_selection(msg(selectionPayload=dict(elementId="dup", path="x")), CUR, els)[0], "missing")

    def test_unsupported_and_stale(self):
        self.assertEqual(ei.resolve_selection(msg(selectionKind="wire"), CUR, {})[0], "unsupported")
        self.assertEqual(ei.resolve_selection(msg(artifactRef=dict(revisionDigest="old")), CUR, {"u0": ["p"]})[0], "stale")
        self.assertEqual(ei.resolve_selection(msg(snapshotId="S0"), CUR, {"u0": ["p"]})[0], "stale")
        self.assertEqual(ei.resolve_selection(msg(profileId="P2"), CUR, {"u0": ["p"]})[0], "stale")

    def test_overlay_is_separate_and_no_invented_elements(self):
        base = "<svg/>"
        before = ei.digest(base)
        ov = ei.make_overlay(base, ["u0", "ghost"], {"u0"})
        self.assertEqual(ov["highlights"], ["u0"])
        self.assertEqual(ov["unsupported"], ["ghost"])
        self.assertEqual(ov["baseDigest"], before)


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
        proc = subprocess.run([sys.executable, "sael_mcp.py", "--project", "examples/sync_fifo"], cwd=ROOT,
            input=json.dumps(dict(jsonrpc="2.0", id=1, method="tools/list")) + "\n",
            text=True, capture_output=True, timeout=30, check=True)
        tools = json.loads(proc.stdout)["result"]["tools"]
        self.assertEqual(ei.check_tools(tools), [])
        self.assertEqual(ei.check_tools([dict(name="w")]), ["w"])

    def test_write_tool_rejected(self):
        self.assertFalse([n for n in sael_mcp.TOOLS if n.startswith(("write", "set", "update", "delete"))])
        proc = subprocess.run([sys.executable, "sael_mcp.py", "--project", "examples/sync_fifo"], cwd=ROOT,
            input=json.dumps(dict(jsonrpc="2.0", id=1, method="tools/call",
                                  params=dict(name="write_record", arguments={}))) + "\n",
            text=True, capture_output=True, timeout=30, check=True)
        self.assertTrue(json.loads(proc.stdout)["result"]["isError"])


if __name__ == "__main__":
    unittest.main()

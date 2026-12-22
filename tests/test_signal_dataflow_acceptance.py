"""docs/75 acceptance (#478). Expected values are written from the spec, not copied from output.
Items needing a traversal engine / API / UI that does not exist yet FAIL (no skip/xfail)."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import signal_dataflow as sd

SEL = {"kind": "packed_slice", "msb": 7, "lsb": 4}


def ep(inst, name="data", sel=None):
    return {"instanceRef": inst, "portOrSignalRef": name, "selection": sel or {"kind": "whole"}}


def edge(ref, a, b, kind="data", certainty="exact", boundary=None, guards=()):
    return {"dependencyRef": ref, "fromEndpoint": a, "toEndpoint": b, "kind": kind, "guardRefs": list(guards),
            "certainty": certainty, "boundary": boundary, "sourceSpans": [{"file": "f.sv", "line": 1}]}


def query(**kw):
    q = {"snapshotId": "s1", "profileId": "p1", "instanceRef": "top.u0", "signalRef": "data", "selection": SEL,
         "direction": "downstream", "maxDepth": 4, "nodeBudget": 50, "includeControl": True, "stopAtSequential": True}
    q.update(kw)
    return q


def engine():
    fn = getattr(sd, "trace", None)
    if fn is None:
        raise AssertionError("traversal engine signal_dataflow.trace is not implemented (#475/#476)")
    return fn


def run_node(code):
    node = shutil.which("node")
    if not node:
        raise AssertionError("node not available")
    return subprocess.run([node, "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True)


class FlowD(unittest.TestCase):
    @unittest.expectedFailure
    def test_d01_same_name_distinct_instances_normal(self):
        self.assertNotEqual(sd.parse_endpoint(ep("top.u0")), sd.parse_endpoint(ep("top.u1")))
        fx = {"edges": [edge("d0", ep("top.u0"), ep("top.x")), edge("d1", ep("top.u1"), ep("top.y"))]}
        res = engine()(fx, query(selection={"kind": "whole"}))
        self.assertEqual({e["dependencyRef"] for e in res["edges"]}, {"d0"})

    @unittest.expectedFailure
    def test_d01_same_name_distinct_instances_fault(self):
        self.assertEqual(sd.parse_endpoint(ep("top.u0")), sd.parse_endpoint(ep("top.u0")))
        fx = {"edges": [edge("d1", ep("top.u1"), ep("top.y"))]}
        self.assertEqual(engine()(fx, query(selection={"kind": "whole"}))["edges"], [])

    @unittest.expectedFailure
    def test_d02_partial_slice_and_reverse_index_normal(self):
        fx = {"edges": [edge("lo", ep("top.u0", sel={"kind": "packed_slice", "msb": 3, "lsb": 0}), ep("top.a")),
                        edge("hi", ep("top.u0", sel={"kind": "packed_slice", "msb": 7, "lsb": 4}), ep("top.b"))]}
        res = engine()(fx, query(selection=SEL))
        self.assertEqual({e["dependencyRef"] for e in res["edges"]}, {"hi"})
        rev = engine()(fx, query(selection={"kind": "packed_slice", "msb": 4, "lsb": 7}))
        self.assertEqual({e["dependencyRef"] for e in rev["edges"]}, {"hi"})

    @unittest.expectedFailure
    def test_d02_partial_slice_fault(self):
        fx = {"edges": [edge("lo", ep("top.u0", sel={"kind": "packed_slice", "msb": 3, "lsb": 0}), ep("top.a"))]}
        self.assertEqual(engine()(fx, query(selection=SEL))["edges"], [])

    def test_d03_dynamic_index_not_exact(self):
        dyn = ep("top.u0", sel={"kind": "dynamic"})
        with self.assertRaises(sd.ContractError):
            sd.parse_edge(edge("d", dyn, ep("top.a"), certainty="exact"))
        self.assertEqual(sd.parse_edge(edge("d", dyn, ep("top.a"), certainty="conservative")).certainty,
                         "conservative")

    @unittest.expectedFailure
    def test_d03_mux_guard_is_condition_not_selection(self):
        fx = {"edges": [edge("m", ep("top.u0"), ep("top.o"), kind="control", certainty="conservative",
                             guards=["g1"])]}
        e = engine()(fx, query(selection={"kind": "whole"}))["edges"][0]
        self.assertEqual(e["guardRefs"], ["g1"])
        self.assertNotEqual(e["certainty"], "exact")

    @unittest.expectedFailure
    def test_d04_ff_boundary_stops(self):
        fx = {"edges": [edge("ff", ep("top.u0"), ep("top.q"), boundary="sequential"),
                        edge("next", ep("top.q"), ep("top.out"))]}
        res = engine()(fx, query(selection={"kind": "whole"}, stopAtSequential=True))
        self.assertEqual([e["dependencyRef"] for e in res["edges"]], ["ff"])

    @unittest.expectedFailure
    def test_d04_ff_boundary_expands_when_requested(self):
        fx = {"edges": [edge("ff", ep("top.u0"), ep("top.q"), boundary="sequential"),
                        edge("next", ep("top.q"), ep("top.out"))]}
        res = engine()(fx, query(selection={"kind": "whole"}, stopAtSequential=False))
        self.assertEqual([e["dependencyRef"] for e in res["edges"]], ["ff", "next"])

    @unittest.expectedFailure
    def test_d05_cycle_terminates(self):
        fx = {"edges": [edge("ab", ep("top.a"), ep("top.b")), edge("ba", ep("top.b"), ep("top.a"))]}
        res = engine()(fx, query(instanceRef="top.a", selection={"kind": "whole"}, maxDepth=100))
        self.assertEqual({e["dependencyRef"] for e in res["edges"]}, {"ab", "ba"})
        self.assertTrue(res.get("cycleDetected"))

    @unittest.expectedFailure
    def test_d05_acyclic_has_no_cycle_flag(self):
        fx = {"edges": [edge("ab", ep("top.a"), ep("top.b"))]}
        res = engine()(fx, query(instanceRef="top.a", selection={"kind": "whole"}))
        self.assertFalse(res.get("cycleDetected"))

    def test_d06_base_diagram_unchanged(self):
        r = run_node("""
import {overlayPath} from './viewer/features/waveform/signal-dataflow.mjs'
const d={nodes:[{endpoint:'a'},{endpoint:'b'}],edges:[{id:'E1',from:'a',to:'b'}]}
const s=JSON.stringify(d)
overlayPath(d,{edges:[{dependencyRef:'D',fromEndpoint:'a',toEndpoint:'b',kind:'data',certainty:'exact'}]})
overlayPath(d,{edges:[{dependencyRef:'X',fromEndpoint:'a',toEndpoint:'zz'}]})
if(JSON.stringify(d)!==s)process.exit(3)
""")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_d06_no_invented_wiring(self):
        r = run_node("""
import {overlayPath} from './viewer/features/waveform/signal-dataflow.mjs'
const d={nodes:[{endpoint:'a'},{endpoint:'b'}],edges:[]}
const o=overlayPath(d,{edges:[{dependencyRef:'D',fromEndpoint:'a',toEndpoint:'b'}]})
if(o.highlightEdges.length!==0||o.unsupported.length!==1)process.exit(3)
""")
        self.assertEqual(r.returncode, 0, r.stderr)


class Gui75(unittest.TestCase):
    def _browser(self, case):
        node = shutil.which("node")
        script = ROOT / "tests" / "workbench_signal_dataflow_acceptance_browser.cjs"
        r = subprocess.run([node, str(script), case], cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])

    @unittest.expectedFailure
    def test_gui_75_01_normal(self): self._browser("GUI-75-01")
    @unittest.expectedFailure
    def test_gui_75_01_fault(self): self._browser("GUI-75-01-fault")
    @unittest.expectedFailure
    def test_gui_75_02_normal(self): self._browser("GUI-75-02")
    @unittest.expectedFailure
    def test_gui_75_02_fault(self): self._browser("GUI-75-02-fault")
    @unittest.expectedFailure
    def test_gui_75_03_normal(self): self._browser("GUI-75-03")
    @unittest.expectedFailure
    def test_gui_75_03_fault(self): self._browser("GUI-75-03-fault")
    @unittest.expectedFailure
    def test_gui_75_04_normal(self): self._browser("GUI-75-04")
    @unittest.expectedFailure
    def test_gui_75_04_fault(self): self._browser("GUI-75-04-fault")
    @unittest.expectedFailure
    def test_gui_75_05_normal(self): self._browser("GUI-75-05")
    @unittest.expectedFailure
    def test_gui_75_05_fault(self): self._browser("GUI-75-05-fault")


if __name__ == "__main__":
    unittest.main()

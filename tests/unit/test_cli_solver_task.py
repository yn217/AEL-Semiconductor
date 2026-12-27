"""EXP-AT-06 product entry: `sael solver-task` runs the candidate adapter on a JSON task through the real CLI."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BOOL = {"kind": "bool"}
U8 = {"kind": "bv", "width": 8, "signed": False}


def var(name):
    return dict(op="var", name=name)


def lit(type_, value):
    return dict(op="lit", type=type_, value=value)


def op(name, *args):
    return dict(op=name, args=list(args))


def task(**changes):
    base = dict(id="TASK-CLI-1", snapshotId="SNAP-1", profileId="P-1", modelDigest="model-1",
                adapterVersion="candidate-1", kind="satisfiability", types={"x": U8},
                domain=lit(BOOL, True), assumptions=[], terms=dict(condition=op("eq", var("x"), lit(U8, 3))),
                timeoutMs=1000, resourceLimit=100000)
    return dict(base, **changes)


class SolverTaskCli(unittest.TestCase):
    def run_cli(self, payload, raw=None):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "task.json"
            path.write_text(raw if raw is not None else json.dumps(payload), encoding="utf8")
            return subprocess.run([sys.executable, "-B", str(ROOT / "sael.py"), "--format", "json",
                                   "solver-task", str(path)], capture_output=True, text=True,
                                  encoding="utf8", timeout=120)

    def test_satisfiable_task_returns_confirmed_witness_with_exit_zero(self):
        done = self.run_cli(task())
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result["status"], result["scope"], result["assumptionStatus"]),
                         ("sat", "condition_only", "consistent"))
        self.assertEqual(result["witnessReplay"], "CONFIRMED")
        self.assertEqual(result["witness"][0]["values"][0], dict(id="x", type=U8, value=3))

    def test_unsatisfiable_task_is_defined_but_not_a_witness(self):
        done = self.run_cli(task(terms=dict(condition=op("and", op("eq", var("x"), lit(U8, 1)),
                                                          op("eq", var("x"), lit(U8, 2))))))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["status"], "unsat")

    def test_inconsistent_assumption_is_not_a_success(self):
        assumption = dict(id="A", origin="spec", sourceAnchorRefs=["ANC-1"], reviewState="approved",
                          expression=lit(BOOL, False))
        done = self.run_cli(task(assumptions=[assumption]))
        self.assertEqual(done.returncode, 3, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result["status"], result["assumptionStatus"]), ("unknown", "inconsistent"))

    def test_unapproved_assumption_is_unsupported(self):
        assumption = dict(id="A", origin="ai", sourceAnchorRefs=[], reviewState="proposed",
                          expression=lit(BOOL, True))
        done = self.run_cli(task(assumptions=[assumption]))
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(json.loads(done.stdout)["status"], "unsupported")

    def test_bounded_reachability_is_scoped_bounded_and_reaches_within_bound(self):
        model = dict(state=["x"], initial=op("eq", var("x"), lit(U8, 0)),
                     transition=op("and", op("eq", var("x"), lit(U8, 0)), op("eq", var("next.x"), lit(U8, 1))))
        done = self.run_cli(task(kind="reachability", transitionModel=model, bound=3,
                                 terms={}, target=op("eq", var("x"), lit(U8, 1))))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result["status"], result["scope"], result["depth"]), ("sat", "bounded", 1))
        self.assertEqual(result["witnessReplay"], "CONFIRMED")

    def test_bounded_miss_is_unsat_only_inside_the_bound(self):
        model = dict(state=["x"], initial=op("eq", var("x"), lit(U8, 0)),
                     transition=op("and", op("eq", var("x"), lit(U8, 0)), op("eq", var("next.x"), lit(U8, 1))))
        done = self.run_cli(task(kind="reachability", transitionModel=model, bound=0,
                                 terms={}, target=op("eq", var("x"), lit(U8, 1))))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result["status"], result["interpretation"]), ("unsat", "bounded_no_witness"))
        self.assertNotIn("witness", result)

    def test_malformed_json_fails_without_a_traceback(self):
        done = self.run_cli(None, raw="[1, 2]")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()

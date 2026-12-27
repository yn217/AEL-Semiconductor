import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_pipeline as cp  # noqa: E402
import contract_runner_plan as crp  # noqa: E402
from contract_execution import AttemptStore  # noqa: E402

PY = sys.executable
BASE = "b" * 40
EXPECTED = {"run_a.py", "run_b.py"}


def resolve(argv):
    return [PY] + argv[1:]


def observe_stdout(path, result):
    return [{"caseId": "c1", "actual": result["stdout"].decode().strip()}]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "checkout"
        self.root.mkdir()
        self.store = AttemptStore(Path(self._tmp.name) / "store")

    def write(self, files):
        for name, text in files.items():
            (self.root / name).write_text(text, encoding="utf-8")
        return {n: crp.git_blob_sha1((self.root / n).read_bytes()) for n in files}

    def runner(self, path, blob, deps=(), timeout=5000):
        return {"path": path, "blob": blob, "argv": ["python3", path], "runtime": "Python 3",
                "externalDependencies": [], "dependencyClosure": "direct_static_only",
                "classification": "candidate_schema", "executionStatus": "not_run",
                "productAcceptance": False, "inputs": [], "dependsOnRunners": list(deps),
                "timeoutMs": timeout, "outputContract": "legacy_process_only"}

    def plan(self, runners):
        return {"version": "0.99f", "baseline": BASE, "scope": "test", "runners": runners}

    def execute(self, plan, blobs, **kw):
        return cp.execute_plan(plan, run_id="run1", store=self.store, checkout=self.root,
                               baseline_commit=BASE, baseline_blobs=blobs,
                               expected_runners=kw.pop("expected", EXPECTED), resolve_argv=resolve, **kw)

    def test_run_compares_seals_and_publishes(self):
        blobs = self.write({"run_a.py": "print('1')", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]), self.runner("run_b.py", blobs["run_b.py"])])
        exp = {"run_a.py": (["c1"], {"c1": "1"}), "run_b.py": (["c1"], {"c1": "2"})}
        out = self.execute(plan, blobs, expectations=exp, observe=observe_stdout)
        self.assertEqual([a["verdict"] for a in out["attempts"]], ["pass", "pass"])
        self.assertEqual(out["attempts"][0]["caseVerdicts"], {"c1": "pass"})
        self.assertEqual([a["manifestErrors"] for a in out["attempts"]], [[], []])
        self.assertEqual(len(self.store.attempts("run1")), 2)

    def test_case_mismatch_is_fail(self):
        blobs = self.write({"run_a.py": "print('9')", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]), self.runner("run_b.py", blobs["run_b.py"])])
        exp = {"run_a.py": (["c1"], {"c1": "1"})}
        out = self.execute(plan, blobs, expectations=exp, observe=observe_stdout)
        self.assertEqual(out["attempts"][0]["verdict"], "fail")
        self.assertEqual(out["attempts"][0]["caseVerdicts"], {"c1": "fail"})

    def test_nonzero_exit_is_never_pass_even_if_cases_match(self):
        blobs = self.write({"run_a.py": "import sys; print('1'); sys.exit(3)", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]), self.runner("run_b.py", blobs["run_b.py"])])
        exp = {"run_a.py": (["c1"], {"c1": "1"})}
        out = self.execute(plan, blobs, expectations=exp, observe=observe_stdout)
        self.assertEqual(out["attempts"][0]["caseVerdicts"], {"c1": "pass"})
        self.assertEqual(out["attempts"][0]["verdict"], "fail")
        self.assertEqual(out["attempts"][0]["manifestErrors"], [])

    def test_executed_attempt_records_started_at(self):
        blobs = self.write({"run_a.py": "print('1')", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]), self.runner("run_b.py", blobs["run_b.py"])])
        self.execute(plan, blobs)
        stored = self.store.attempts("run1")
        self.assertTrue(all(a["startedAt"] for a in stored))

    def test_no_case_output_is_unknown_but_still_sealed(self):
        blobs = self.write({"run_a.py": "print('1')", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]), self.runner("run_b.py", blobs["run_b.py"])])
        out = self.execute(plan, blobs)
        self.assertEqual(out["attempts"][0]["verdict"], "unknown")
        self.assertEqual(out["attempts"][0]["manifestErrors"], [])

    def test_preflight_blob_mismatch_blocks_every_run(self):
        blobs = self.write({"run_a.py": "open('marker_a.txt','w').close()",
                            "run_b.py": "open('marker_b.txt','w').close()"})
        plan = self.plan([self.runner("run_a.py", "0" * 40), self.runner("run_b.py", blobs["run_b.py"])])
        out = self.execute(plan, blobs)
        self.assertTrue(any(e.startswith("PLN-13") for e in out["preflight"]["errors"]))
        self.assertEqual([a["terminationReason"] for a in out["attempts"]], ["blocked", "blocked"])
        self.assertFalse((self.root / "marker_a.txt").exists())
        self.assertFalse((self.root / "marker_b.txt").exists())
        self.assertEqual(len(self.store.attempts("run1")), 2)

    def test_failed_dependency_blocks_dependent(self):
        blobs = self.write({"run_a.py": "import sys; sys.exit(3)",
                            "run_b.py": "open('marker_b.txt','w').close()"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"]),
                          self.runner("run_b.py", blobs["run_b.py"], deps=["run_a.py"])])
        out = self.execute(plan, blobs)
        self.assertEqual([a["runnerId"] for a in out["attempts"]], ["run_a.py", "run_b.py"])
        self.assertEqual(out["attempts"][0]["terminationReason"], "nonzero_exit")
        self.assertEqual(out["attempts"][1]["terminationReason"], "blocked")
        self.assertFalse((self.root / "marker_b.txt").exists())

    def test_timeout_is_recorded(self):
        blobs = self.write({"run_a.py": "import time; time.sleep(30)", "run_b.py": "print('2')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"], timeout=300),
                          self.runner("run_b.py", blobs["run_b.py"])])
        out = self.execute(plan, blobs)
        self.assertEqual(out["attempts"][0]["terminationReason"], "timeout")
        self.assertEqual(out["attempts"][0]["manifestErrors"], [])

    def test_invalid_plan_schema_records_nothing(self):
        blobs = self.write({"run_a.py": "print('1')"})
        plan = self.plan([self.runner("run_a.py", blobs["run_a.py"])])
        plan["version"] = "0.0"
        out = self.execute(plan, blobs, expected={"run_a.py"})
        self.assertFalse(out["preflight"]["formatValid"])
        self.assertEqual(out["attempts"], [])
        self.assertEqual(self.store.attempts("run1"), [])


if __name__ == "__main__":
    unittest.main()

import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import contract_runner_plan as crp  # noqa: E402

PLAN_PATH = ROOT / "tests" / "readiness" / "contract-runner-plan-v099f.json"
TEXT = PLAN_PATH.read_text(encoding="utf-8")
PLAN = crp.load_plan_strict(TEXT)
BASE = PLAN["baseline"]
BLOBS = crp.git_tree_blobs(BASE)
EXPECTED = [r["path"] for r in PLAN["runners"]]


def export_baseline(dest):
    # Working trees here may hold CRLF (autocrlf); compare against exact blob bytes.
    for path, sha in BLOBS.items():
        if path in NEEDED:
            f = Path(dest) / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(subprocess.run(["git", "cat-file", "blob", sha], cwd=ROOT, capture_output=True, check=True).stdout)


NEEDED = {x for r in PLAN["runners"] for x in [r["path"]] + [i["path"] for i in r["inputs"]]}
_TMP = tempfile.TemporaryDirectory()
export_baseline(_TMP.name)


def run(plan, blobs=BLOBS, expected=EXPECTED, root=None):
    root = root or _TMP.name
    return crp.validate_plan(plan, baseline_commit=BASE, baseline_blobs=blobs,
                             expected_runners=expected, checkout_root=root)


def codes(res):
    return [e.split(":")[0] for e in res["errors"]]


class RunnerPlanTest(unittest.TestCase):
    def test_pln01_current_plan(self):
        res = run(PLAN)
        self.assertEqual(res["errors"], [], res["errors"])
        for k in ("formatValid", "baselineMatch", "runnerSetMatch", "directInputsMatch", "graphValid"):
            self.assertTrue(res[k], k)
        self.assertEqual(res["closureStatus"], "direct_only")
        self.assertFalse(res["formalExecutionPermitted"])
        self.assertFalse(res["productAcceptance"])
        self.assertEqual(len(res["executionOrder"]), 20)
        self.assertIn("PLN-17:closure_direct_only", res["formalBlockers"])

    def test_pln02_duplicate_key(self):
        with self.assertRaises(ValueError):
            crp.load_plan_strict('{"a":1,"a":2}')

    def test_nan_rejected(self):
        with self.assertRaises(ValueError):
            crp.load_plan_strict('{"a":NaN}')

    def test_pln03_unknown_field(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["extra"] = 1
        res = run(p)
        self.assertFalse(res["formatValid"])

    def test_pln04_missing_runner(self):
        p = copy.deepcopy(PLAN)
        p["runners"].pop()
        self.assertIn("PLN-04", codes(run(p)))

    def test_pln04_same_count_different_set(self):
        p = copy.deepcopy(PLAN)
        exp = EXPECTED[:-1] + ["tests/contracts/other.mjs"]
        res = run(p, expected=exp)
        self.assertFalse(res["runnerSetMatch"])

    def test_pln05_duplicate_path(self):
        p = copy.deepcopy(PLAN)
        p["runners"].append(copy.deepcopy(p["runners"][0]))
        res = run(p)
        self.assertIn("PLN-05", codes(res))
        self.assertFalse(res["runnerSetMatch"])

    def test_pln06_baseline_mismatch(self):
        p = copy.deepcopy(PLAN)
        p["baseline"] = "0" * 40
        res = run(p)
        self.assertFalse(res["baselineMatch"])
        self.assertIn("PLN-06", codes(res))

    def test_pln07_dotdot(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["inputs"][0]["path"] = "../x.json"
        self.assertIn("PLN-07", codes(run(p)))

    def test_pln07_absolute(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["inputs"][0]["path"] = "/etc/x"
        self.assertFalse(run(p)["formatValid"])

    def test_pln08_reserved_name(self):
        self.assertEqual(crp.path_problem("tests/NUL.json"), "windows_reserved")
        p = copy.deepcopy(PLAN)
        p["runners"][0]["inputs"][0]["path"] = "tests/con.json"
        self.assertIn("PLN-08", codes(run(p)))

    def test_pln09_case_collision(self):
        p = copy.deepcopy(PLAN)
        a = p["runners"][0]["inputs"][0]
        p["runners"][1]["inputs"].append({"path": a["path"].upper(), "blob": a["blob"]})
        self.assertIn("PLN-09", codes(run(p)))

    def test_pln10_symlink_or_nonblob(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["inputs"][0]["path"] = "tests/contracts/not-in-baseline.json"
        res = run(p)
        self.assertIn("PLN-10", codes(res))
        self.assertFalse(res["directInputsMatch"])
        blobs = dict(BLOBS)
        del blobs[PLAN["runners"][0]["inputs"][0]["path"]]  # e.g. symlink mode entries are excluded
        self.assertIn("PLN-10", codes(run(PLAN, blobs=blobs)))

    def test_pln11_argv_mismatch(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["argv"][1] = EXPECTED[1]
        self.assertIn("PLN-11", codes(run(p)))

    def test_pln12_runtime_mismatch(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["runtime"] = "Python 3"
        self.assertIn("PLN-12", codes(run(p)))

    def test_pln13_blob_mismatch(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["blob"] = "1" * 40
        res = run(p)
        self.assertIn("PLN-13", codes(res))
        self.assertFalse(res["directInputsMatch"])

    def test_pln13_conflicting_blob_same_path(self):
        p = copy.deepcopy(PLAN)
        a = p["runners"][0]["inputs"][0]
        p["runners"][1]["inputs"].append({"path": a["path"], "blob": "2" * 40})
        self.assertIn("PLN-13", codes(run(p)))

    def test_pln13_checkout_bytes_differ(self):
        with tempfile.TemporaryDirectory() as d:
            rel = PLAN["runners"][0]["path"]
            f = Path(d) / rel
            f.parent.mkdir(parents=True)
            f.write_bytes(b"tampered")
            res = run(PLAN, root=d)
            self.assertIn("PLN-13", codes(res))

    def test_pln14_unknown_dependency(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["dependsOnRunners"] = ["tests/contracts/nope.mjs"]
        res = run(p)
        self.assertIn("PLN-14", codes(res))
        self.assertFalse(res["graphValid"])

    def test_pln14_self_dependency(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["dependsOnRunners"] = [EXPECTED[0]]
        self.assertIn("PLN-14", codes(run(p)))

    def test_pln15_cycle(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["dependsOnRunners"] = [EXPECTED[1]]
        p["runners"][1]["dependsOnRunners"] = [EXPECTED[0]]
        res = run(p)
        self.assertIn("PLN-15", codes(res))
        self.assertFalse(res["graphValid"])

    def test_topological_order_tiebreak(self):
        g = {"b": set(), "a": {"c"}, "c": set()}
        self.assertEqual(crp.topological_order(g), ["b", "c", "a"])

    def test_pln19_unpinned_package(self):
        p = copy.deepcopy(PLAN)
        p["runners"][0]["externalDependencies"] = ["left-pad"]
        res = run(p)
        self.assertIn("PLN-19:external_packages_unpinned", res["formalBlockers"])
        self.assertFalse(res["formalExecutionPermitted"])

    def test_pln20_never_qualified(self):
        res = run(PLAN)
        self.assertFalse(res["isolationQualified"])
        self.assertFalse(res["environmentPinned"])
        self.assertNotEqual(res["closureStatus"], "verified")


if __name__ == "__main__":
    unittest.main()

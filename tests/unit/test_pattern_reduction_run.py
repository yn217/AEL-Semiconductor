from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pattern_reduction_run import _sha, evaluate, main, rerun_matches, save_run, load_run


def pattern(pid, covers, cost=1):
    return dict(id=pid, covers=covers, cost=cost, costUnit="case", profileId="p", signatureVersion="1",
                resetAssumption="r", transactionId="t", resourceCoordinate="c", terminationCondition="e")


def job(**over):
    base = dict(
        runId="run-1", scopeDigest="scope-1", universe=["o1", "o2", "o3"],
        patterns=[pattern("A", ["o1", "o2", "o3"], cost=3), pattern("B", ["o1"]), pattern("C", ["o2"])],
        mandatory=[],
        mutation=dict(before=dict(M1="killed", M2="killed"), after=dict(M1="killed", M2="killed")),
    )
    base.update(over)
    return base


def obligation(oid):
    return dict(id=oid, variables={"x": [0, 1]}, excluded=[], expectations={"0": "a", "1": "b"},
                requiredCheckpoint=dict(observable="ob", phase="post"), sourceRefs=["spec#1"], scopeDigest="scope-1")


class NormalRunTest(unittest.TestCase):
    def test_candidates_and_mapping(self):
        r = evaluate(job())
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["selected"], ["A"])
        self.assertEqual(r["removedPatterns"], ["B", "C"])
        self.assertEqual(sorted(m["target"] for m in r["obligationMappings"]), ["o1", "o2"])
        self.assertTrue(all(m["survivor"] == "A" for m in r["obligationMappings"]))
        self.assertTrue(r["approvable"])
        self.assertEqual(r["gate"], dict(approvable=True, reasons=[]))

    def test_pairwise_relation_is_candidate_only(self):
        rel = {(x["left"], x["right"]): x["result"] for x in evaluate(job())["pairwiseRelations"]}
        self.assertEqual(rel[("A", "B")], "right_included_in_left_candidate")
        self.assertEqual(rel[("A", "C")], "right_included_in_left_candidate")
        self.assertEqual(rel[("B", "C")], "disjoint")

    def test_record_declares_scope_versions_and_limitations(self):
        r = evaluate(job())
        self.assertEqual(r["scopeDigest"], "scope-1")
        self.assertIn("no_external_solver", r["limitations"])
        self.assertIn("pattern_reduction_run", r["reproduce"])

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            record = evaluate(job())
            path = save_run(record, d)
            loaded = load_run(path)
            self.assertEqual({k: v for k, v in loaded.items() if k != "recordDigest"}, json.loads(json.dumps(record)))


class GateTest(unittest.TestCase):
    def test_missing_mutation_blocks_approval(self):
        r = evaluate(job(mutation=None))
        self.assertFalse(r["approvable"])
        self.assertIn("mutation evidence not provided", r["gate"]["reasons"])

    def test_detection_regression_blocks(self):
        r = evaluate(job(mutation=dict(before=dict(M1="killed"), after=dict(M1="survived"))))
        self.assertFalse(r["approvable"])
        self.assertIn("detection regression: M1", r["gate"]["reasons"])

    def test_refutation_witness_blocks_merge(self):
        r = evaluate(job(refutations=[dict(obligation=obligation("o1"), checkpoints=[])]))
        self.assertEqual(r["refutations"][0]["witnessCount"], 2)
        self.assertFalse(r["approvable"])
        self.assertFalse(r["proposal"]["approvable"])
        self.assertIn("refutation witness: o1", r["gate"]["reasons"])

    def test_unsatisfied_after_reduction_blocks(self):
        r = evaluate(job(universe=["o1", "o2", "o3", "o4"]))
        self.assertFalse(r["approvable"])
        self.assertTrue(any("unsatisfied" in x for x in r["gate"]["reasons"]))


class AbnormalRunTest(unittest.TestCase):
    def test_missing_scope_is_unknown(self):
        self.assertEqual(evaluate(job(scopeDigest=""))["status"], "unknown")
        self.assertEqual(evaluate(job(scopeDigest=None))["status"], "unknown")

    def test_duplicate_or_missing_pattern_id_is_unknown(self):
        dup = job(patterns=[pattern("A", ["o1"]), pattern("A", ["o2"])])
        self.assertEqual(evaluate(dup)["status"], "unknown")
        self.assertEqual(evaluate(job(patterns=[]))["status"], "unknown")

    def test_mixed_cost_units_are_unknown(self):
        mixed = job(patterns=[pattern("A", ["o1", "o2", "o3"]), dict(pattern("B", ["o1"]), costUnit="sec")])
        self.assertEqual(evaluate(mixed)["status"], "unknown")

    def test_unknown_mandatory_is_unknown(self):
        self.assertEqual(evaluate(job(mandatory=["Z"]))["status"], "unknown")

    def test_malformed_refutation_input_is_unknown(self):
        r = evaluate(job(refutations=[dict(checkpoints=[])]))
        self.assertEqual(r["status"], "unknown")

    def test_invalid_run_id_rejected(self):
        for bad in ("../x", "", "a b", None, "x" * 65):
            with self.assertRaises(ValueError):
                evaluate(job(runId=bad))

    def test_existing_run_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            save_run(evaluate(job()), d)
            with self.assertRaises(FileExistsError):
                save_run(evaluate(job()), d)

    def test_tampered_record_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = save_run(evaluate(job()), d)
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            record["approvable"] = False
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f)
            with self.assertRaises(ValueError):
                load_run(path)


class ReproduceTest(unittest.TestCase):
    def test_saved_run_stores_input_and_reproduces(self):
        with tempfile.TemporaryDirectory() as d:
            record = evaluate(job(snapshotId="snap-1", profileId="prof-1"))
            self.assertEqual(record["input"]["runId"], "run-1")
            self.assertEqual((record["snapshotId"], record["profileId"]), ("snap-1", "prof-1"))
            self.assertTrue(rerun_matches(save_run(record, d)))

    def test_altered_input_with_recomputed_digest_does_not_reproduce(self):
        with tempfile.TemporaryDirectory() as d:
            path = save_run(evaluate(job()), d)
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            record["input"]["patterns"][0]["covers"] = ["o1"]
            body = {k: v for k, v in record.items() if k != "recordDigest"}
            record["recordDigest"] = _sha(body)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertFalse(rerun_matches(path))

    def test_rerun_command_exits_zero_for_saved_run(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            path = save_run(evaluate(job()), d)
            self.assertEqual(main(["rerun", path]), 0)

    def test_rerun_command_rejects_bad_usage_and_tampered_record(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", d]), 2)
            path = save_run(evaluate(job()), d)
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            record["approvable"] = False
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertEqual(main(["rerun", path]), 1)


if __name__ == "__main__":
    unittest.main()

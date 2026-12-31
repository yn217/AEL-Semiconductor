from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pattern_reduction_run import _sha, evaluate, main, rerun_matches, save_run, load_run
from pattern_reduction import build_merge_proposal


def pattern(pid, covers, cost=1):
    covers = [dict(key=c, basis="exact", sourceRefs=["spec#1"]) if isinstance(c, str) else c for c in covers]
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
    def test_project_cli_binds_reduction_to_current_profile(self):
        from sael.cli.main import execute, parse
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'sael.project.yaml').touch()
            path = root / 'job.json'
            path.write_text(json.dumps(job(snapshotId='s', profileId='p')), encoding='utf8')
            model = SimpleNamespace(root=root, snapshot_id='s', profile='p', fatal=False)
            args = parse(['--project', folder, 'pattern-reduction', '--input', 'job.json'])
            with patch('sael.source.model_loader.load', return_value=model), patch('sael.cli.main.report', return_value={}):
                result, code = execute(args)
                self.assertEqual(code, 0)
                self.assertEqual(result['data']['selected'], ['A'])
                model.profile = 'other'
                with self.assertRaisesRegex(ValueError, 'snapshot and profile'):
                    execute(args)

    def test_save_rejects_path_traversal_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                save_run(dict(runId="../outside"), d)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_candidates_and_mapping(self):
        r = evaluate(job())
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["selected"], ["A"])
        self.assertEqual(r["removedPatterns"], ["B", "C"])
        self.assertEqual(sorted(m["target"] for m in r["obligationMappings"]), ["o1", "o2"])
        self.assertTrue(all(m["survivor"] == "A" for m in r["obligationMappings"]))
        self.assertTrue(r["approvable"])
        self.assertEqual(r["gate"], dict(approvable=True, reasons=[]))

    def test_pairwise_obligation_mapping_is_not_stimulus_evidence(self):
        pairs = evaluate(job())["pairwiseRelations"]
        self.assertTrue(all(x["result"] == "unknown" for x in pairs))
        rel = {(x["left"], x["right"]): x["obligationMappingRelation"]["result"] for x in pairs}
        self.assertEqual(rel[("A", "B")], "right_included_in_left_candidate")
        self.assertEqual(rel[("A", "C")], "right_included_in_left_candidate")
        self.assertEqual(rel[("B", "C")], "disjoint")

    def test_pairwise_uses_stimulus_values_independently_of_obligations(self):
        a, b = pattern("A", ["o1"]), pattern("B", ["o1"])
        a["stimulusSet"], b["stimulusSet"] = [0, 1], [1, 2]
        pair = evaluate(job(patterns=[a, b]))["pairwiseRelations"][0]
        self.assertEqual(pair["result"], "partial_overlap")
        self.assertEqual(pair["stimulusRelation"]["leftOnly"], [0])
        self.assertEqual(pair["obligationMappingRelation"]["result"], "equivalent_candidate")

    def test_merge_rejects_survivor_with_missing_stimulus(self):
        source, survivor = pattern("A", ["o1"]), pattern("B", ["o1"])
        source["stimulusSet"], survivor["stimulusSet"] = [0, 1], [0]
        proposal = build_merge_proposal("merge", ["A"], ["B"], [source, survivor], "scope-1")
        self.assertFalse(proposal["approvable"])
        self.assertEqual(proposal["unmatchedTargets"], ["o1"])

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

    def test_undecided_refutation_blocks_even_outside_the_merge(self):
        undecided = {
            "expectation TBD": dict(obligation("o9"), expectations={}),
            "scope empty": dict(obligation("o9"), excluded=[dict(x=0), dict(x=1)]),
            "bound exceeded": dict(obligation("o9"), variables={str(i): [0, 1] for i in range(20)}),
        }
        for name, ob in undecided.items():
            with self.subTest(name):
                r = evaluate(job(refutations=[dict(obligation=ob, checkpoints=[])]))
                self.assertFalse(r["approvable"])
                self.assertIn("refutation unresolved: o9", r["gate"]["reasons"])


def covered(key, refs):
    return dict(key=key, basis="exact", sourceRefs=refs)


def scoped(pid, covers, **over):
    base = dict(pattern(pid, covers), snapshotId="s", scopeDigest="d", assumptionDigest="a",
                checkerSemanticsVersion="c")
    base.update(over)
    return base


class EvidenceAndScopeTest(unittest.TestCase):
    def scope(self, **over):
        base = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                    assumptionDigest="a", checkerSemanticsVersion="c")
        base.update(over)
        return base

    def test_matching_scope_and_evidence_is_approvable_and_keeps_survivor_evidence(self):
        patterns = [scoped("A", [covered("o1", ["spec#1"]), covered("o2", ["spec#1"]), covered("o3", ["spec#1"])], cost=3),
                    scoped("B", [covered("o1", ["spec#1"])]),
                    scoped("C", [covered("o2", ["spec#1"])])]
        r = evaluate(job(patterns=patterns, comparisonScope=self.scope()))
        self.assertTrue(r["approvable"])
        self.assertIn(dict(survivorRef="A", target="o1", evidenceRefs=["spec#1"]), r["proposal"]["survivorMappings"])

    def test_evidence_mismatch_blocks_merge(self):
        patterns = [pattern("A", []), pattern("B", [])]
        patterns[0]["covers"] = [covered("o1", ["spec#1"]), covered("o2", ["spec#1"]), covered("o3", ["spec#1"])]
        patterns[1]["covers"] = [covered("o1", ["spec#2"])]
        r = evaluate(job(patterns=patterns))
        self.assertFalse(r["proposal"]["approvable"])
        self.assertIn("evidence refs differ for o1; not merged", r["proposal"]["diagnostics"])
        self.assertEqual(r["obligationMappings"], [])

    def test_scope_mismatch_in_run_blocks_approval(self):
        patterns = [scoped("A", [covered("o1", ["spec#1"]), covered("o2", ["spec#1"]), covered("o3", ["spec#1"])], cost=3),
                    scoped("B", [covered("o1", ["spec#1"])], signatureVersion="2")]
        r = evaluate(job(patterns=patterns, comparisonScope=self.scope()))
        self.assertFalse(r["approvable"])
        self.assertIn("scope differs: B (signatureVersion)", r["gate"]["reasons"])

    def test_missing_profile_field_is_not_silently_merged(self):
        removed = pattern("B", ["o1"])
        del removed["resetAssumption"]
        r = evaluate(job(patterns=[pattern("A", ["o1", "o2", "o3"], cost=3), removed, pattern("C", ["o2"])]))
        self.assertFalse(r["approvable"])
        self.assertIn("B unresolved: resetAssumption", r["gate"]["reasons"])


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

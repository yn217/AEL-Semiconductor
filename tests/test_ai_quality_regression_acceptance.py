"""AI-88 acceptance pairs. All files and queues are isolated temporary fixtures.

Expected outcomes follow docs/88 §5 and §7.4. These tests exercise local
deterministic paths with a fixture generator and reviewer, without a model call.
"""
import tests  # checkout bootstrap
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import ai_quality_regression as quality
import ai_generation_queue as generation
import ai_verification_generation as generation_model
import exploration_queue as queue
import rtl_intent_extraction as rtl
import semantic_trace_metrics as trace


def key(i):
    return generation_model.target_key("OB-" + str(i), "P", "v1")


def candidate(k, anchor="ANC"):
    obligation, profile = json.loads(k)[:2]
    return dict(title="Reject full write", kind="VerificationPattern", requirements=["REQ"],
                viewpoints=["BND"], profiles=[profile], method="simulation",
                preconditions=[dict(id="PRE", text="FIFO full")],
                stimulus=[dict(id="ST", event="clock edge", repeat=1, action="request write")],
                expected=[dict(id="CP", stimulusRef="ST", timing="sample", expected="write rejected",
                               observables=["write accepted"], obligationRefs=[obligation])],
                observables=["write accepted"], obligationRefs=[obligation], limitations=[],
                sourceAnchorRefs=[anchor], expectedOrigin="approved_spec",
                detectionRationale="Detect acceptance while full")


def stamp(n):
    return "2026-01-01T00:00:%02dZ" % n


def run_info():
    return dict(runId="RUN", projectId="PROJ", snapshotId="S", profileId="P",
                planId="PLAN", planRevision=1, inputDigest="digest")


def batch(conn, token, keys, response=None, **over):
    options = dict(snapshot_id="S", profile_id="P", input_digest="digest", generator_id="generator",
                   reviewer_id="reviewer", find_duplicates=lambda c: [],
                   review=lambda c: dict(sideEffect=True, retention=True, conditionInversion=True),
                   clock=lambda: stamp(2))
    options.update(over)
    return generation.process_reviewed_batch(
        conn, "RUN", token, stamp(1), stamp(30),
        response or (lambda ks: {k: [candidate(k)] for k in ks}),
        {k: {"ANC"} for k in keys}, **options)


def span(role, scope="fifo_a", start=0):
    return dict(profileId="P", role=role, artifact="rtl", scope=scope, kind="code",
                byteStart=start, byteEnd=start + 10)


def score_roles(required, detected):
    gold = [dict(id="C", required=[dict(id=r, role=r) for r in required])]
    results = [dict(caseId="C", status="ok", candidates=[dict(anchor=r, role=r) for r in detected])]
    return quality.score(gold, results)["metrics"]


class Ai88Acceptance(unittest.TestCase):
    def test_ai_88_01_condition_priority_and_scope_faults(self):
        self.assertTrue(rtl.boolean_equivalent("req && !full", "!full && req"))
        self.assertFalse(rtl.boolean_equivalent("req && !full", "req && full"))
        required = [[span("high"), span("low", start=20)]]
        self.assertTrue(trace.score_case(required, [span("high"), span("low", start=20)])["atK"][5]["complete"])
        self.assertEqual(trace.score_case(required, [span("low", start=20)])["atK"][5]["recall"], 0.5)
        scoped = [[span("hold")]]
        self.assertEqual(trace.score_case(scoped, [span("hold")])["wrongScope"], 0)
        self.assertEqual(trace.score_case(scoped, [span("hold", scope="fifo_b")])["wrongScope"], 1)
        self.assertEqual(quality.verdict(dict(executed=False, failures=0)), "NOT_RUN")

    def test_ai_88_02_stop_and_restart_preserves_targets(self):
        keys = [key(i) for i in range(120)]
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "queue.sqlite")
            conn = queue.open_queue(path)
            generation.start_run(conn, run_info(), keys, stamp(0))
            for i in range(10):
                batch(conn, "first" + str(i), keys)
            self.assertEqual(generation.counts(conn, "RUN")["unprocessed"], 70)
            conn.close()
            conn = queue.open_queue(path)
            try:
                generation.start_run(conn, run_info(), keys, stamp(3))
                for i in range(14):
                    batch(conn, "resume" + str(i), keys)
                self.assertEqual(generation.counts(conn, "RUN")["targetsProcessed"], 120)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM exploration_item").fetchone()[0], 120)
                with self.assertRaises(queue.QueueError):
                    generation.start_run(conn, run_info(), list(reversed(keys)), stamp(3))
            finally:
                conn.close()

    def test_ai_88_03_missing_evidence_and_old_version_rejected(self):
        keys = [key(0)]
        conn = queue.open_queue()
        try:
            generation.start_run(conn, run_info(), keys, stamp(0))
            with self.assertRaises(queue.QueueError):
                batch(conn, "stale", keys, snapshot_id="OLD")
            batch(conn, "bad", keys, response=lambda ks: {ks[0]: [candidate(ks[0], "MISSING")]})
            self.assertEqual(generation.counts(conn, "RUN")["targetsProcessed"], 0)
            batch(conn, "good", keys)
            self.assertEqual(generation.counts(conn, "RUN")["targetsProcessed"], 1)
        finally:
            conn.close()

    def test_ai_88_04_candidate_never_approves_or_changes_source(self):
        with TemporaryDirectory() as directory:
            spec = Path(directory) / "spec.txt"
            spec.write_text("Full rejects writes.\n", encoding="utf-8")
            before = spec.read_bytes()
            conn = queue.open_queue()
            try:
                keys = [key(0), key(1)]
                generation.start_run(conn, run_info(), keys, stamp(0))
                batch(conn, "good", keys, limit=1)
                batch(conn, "fault", keys, review=lambda c: dict(
                    sideEffect=True, retention=True, conditionInversion=False))
                counts = generation.counts(conn, "RUN")
                self.assertEqual(counts["byState"], {"needs_review": 1, "queued": 1})
                self.assertEqual(counts["humanApproved"], 0)
                self.assertIsNone(counts["obligationsSatisfied"])
                self.assertEqual(spec.read_bytes(), before)
            finally:
                conn.close()


class QaDetailAcceptance(unittest.TestCase):
    def test_qa_d01_required_roles(self):
        self.assertAlmostEqual(score_roles(["a", "b", "c"], ["a", "b"])["roleRecall"]["value"], 2 / 3)
        self.assertEqual(score_roles(["a", "b", "c"], ["a", "b", "c"])["roleRecall"]["value"], 1)

    def test_qa_d02_duplicates(self):
        normal = score_roles(["a", "b"], ["a"])
        duplicate = score_roles(["a", "b"], ["a", "a"])
        self.assertEqual(normal["roleRecall"], duplicate["roleRecall"])
        self.assertEqual(duplicate["duplicates"], 1)

    def test_qa_d03_empty_gold(self):
        self.assertIsNone(score_roles([], [])["recall"]["value"])
        self.assertEqual(score_roles([], ["extra"])["precision"]["status"], "N/A")

    def test_qa_d04_normal_false_alarm(self):
        gold = [dict(id="A", control=True), dict(id="B", control=True)]
        clean = [dict(caseId=c, status="ok", candidates=[]) for c in ("A", "B")]
        fault = [dict(clean[0], candidates=[dict(anchor="x", role="guard")]), clean[1]]
        self.assertEqual(quality.score(gold, clean)["metrics"]["controlFalseAlarmRate"]["value"], 0)
        self.assertEqual(quality.score(gold, fault)["metrics"]["controlFalseAlarmRate"]["value"], 0.5)

    def test_qa_d05_leak(self):
        gold = dict(goldIds=["GOLD-42"], goldDigest="digest-42")
        self.assertFalse(quality.gold_leaks(dict(units=[dict(unitId="u", text="source")]), gold)["leaked"])
        self.assertTrue(quality.gold_leaks(dict(units=[dict(unitId="u", text="GOLD-42")]), gold)["leaked"])

    def test_qa_d06_budget_stop(self):
        conn = queue.open_queue()
        keys = [key(i) for i in range(120)]
        try:
            generation.start_run(conn, run_info(), keys, stamp(0))
            for i in range(10):
                batch(conn, "batch" + str(i), keys)
            counts = generation.counts(conn, "RUN")
            self.assertEqual((counts["targetsProcessed"], counts["unprocessed"], counts["partial"]), (50, 70, True))
        finally:
            conn.close()

    def test_qa_d07_not_run(self):
        self.assertEqual(quality.verdict({}), "NOT_RUN")
        self.assertEqual(quality.verdict(dict(executed=True, failures=0)), "PASS")
        self.assertEqual(quality.verdict(dict(executed=True, failures=1)), "FAIL")

    def test_qa_d08_same_input(self):
        a = dict(inputDigest="same", recall=0.5)
        b = dict(inputDigest="same", recall=0.75)
        self.assertEqual(quality.compare_baseline(a, b)["recallDelta"], 0.25)
        with self.assertRaises(ValueError):
            quality.compare_baseline(a, dict(b, inputDigest="different"))


if __name__ == "__main__":
    unittest.main()

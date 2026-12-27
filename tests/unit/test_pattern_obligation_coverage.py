import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import BoundedSemaphore, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from task_router import prepare_pattern_task, pattern_obligation_coverage, TaskRouter, ProviderSpec
import serve


class PatternObligationCoverageTest(unittest.TestCase):
    def test_paged_split_preserves_multiple_requirements(self):
        ids = ['REQ-A', 'REQ-B', 'REQ-C']
        model = SimpleNamespace(config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default',
            records={rid: dict(kind='Requirement', title=rid, statement='確認' * 40,
                applicability={'profiles': ['default']}, acceptance=[{'id': 'AC'}], sourceAnchors=[])
                for rid in ids},
            by_kind={'VerificationObligation': [dict(id=f'OB-{rid}-{i}', requirementId=rid,
                acceptanceId='AC', profileId='default', applicability='applicable',
                viewpoint='FUNCTIONAL', condition='条件' * 30) for rid in ids for i in range(35)]})
        cursor, found, total = 0, [], None
        while cursor is not None:
            task, ranges = prepare_pattern_task(model, 'TASK-PAGE', ids, max_context_bytes=2500, batch_start=cursor)
            meta = json.loads(task.preamble)
            total = meta['totalBatches'] if total is None else total
            self.assertEqual(meta['totalBatches'], total)
            for payload in ranges.values():
                for req in json.loads(payload)['requirements']:
                    found.extend(ob['obligationId'] for ob in req['obligations'])
            cursor = meta['nextBatchStart']
        self.assertEqual(found, [f'OB-{rid}-{i}' for rid in ids for i in range(35)])

    def test_oversized_batches_split_without_losing_obligations(self):
        obligations = [dict(id=f'OB-{i:03}', requirementId='REQ-ONE', acceptanceId='AC',
            profileId='default', applicability='applicable', viewpoint='FUNCTIONAL',
            condition='同時読み書き' * 30) for i in range(75)]
        model = SimpleNamespace(config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default',
            records={'REQ-ONE': dict(kind='Requirement', title='One', statement='Check',
                applicability={'profiles': ['default']}, acceptance=[{'id': 'AC'}], sourceAnchors=[])},
            by_kind={'VerificationObligation': obligations})
        limit, cursor, found, range_ids = 2500, 0, [], []
        while cursor is not None:
            task, ranges = prepare_pattern_task(model, 'TASK-PAGE', ['REQ-ONE'],
                                                 max_context_bytes=limit, batch_start=cursor)
            self.assertLessEqual(sum(map(len, ranges.values())), limit)
            for key, raw in ranges.items():
                range_ids.append(key)
                found.extend(ob['obligationId'] for req in json.loads(raw)['requirements']
                             for ob in req['obligations'])
            cursor = json.loads(task.preamble)['nextBatchStart']
        self.assertEqual(found, [ob['id'] for ob in obligations])
        self.assertEqual(len(range_ids), len(set(range_ids)))
        self.assertGreater(len(range_ids), 2)
        with self.assertRaisesRegex(ValueError, 'single pattern obligation'):
            prepare_pattern_task(model, 'TASK-TOO-SMALL', ['REQ-ONE'], max_context_bytes=10)

    def test_snapshot_index_is_shared_across_parallel_plans(self):
        class Counted(list):
            passes = 0

            def __iter__(self):
                self.passes += 1
                return super().__iter__()

        obligations = Counted(dict(id=f'OB-{i}', requirementId=f'REQ-{i}',
            acceptanceId='AC', profileId='default', applicability='applicable',
            viewpoint='FUNC', condition='condition') for i in range(32))
        patterns = Counted(dict(id=f'VP-{i}', title='Pattern', profiles=['default'],
            requirements=[f'REQ-{i}']) for i in range(32))
        model = SimpleNamespace(config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default',
            records={f'REQ-{i}': dict(kind='Requirement', title='One', statement='Check',
                applicability={'profiles': ['default']}, acceptance=[{'id': 'AC'}], sourceAnchors=[])
                for i in range(32)},
            by_kind={'VerificationObligation': obligations, 'VerificationPattern': patterns})
        def plan(i):
            _, ranges = prepare_pattern_task(model, f'TASK-{i}', [f'REQ-{i}'])
            return json.loads(next(iter(ranges.values())))
        with ThreadPoolExecutor(max_workers=8) as pool:
            contexts = list(pool.map(plan, range(32)))
        self.assertEqual((obligations.passes, patterns.passes), (1, 1))
        for i, context in enumerate(contexts):
            self.assertEqual(context['existingPatterns'][0]['id'], f'VP-{i}')
            self.assertEqual(context['requirements'][0]['obligations'][0]['obligationId'], f'OB-{i}')

    def test_parallel_batches_aggregate_all_obligations(self):
        model = SimpleNamespace(config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default",
            records={"REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                applicability={"profiles": ["default"]}, acceptance=[{"id": "AC-1"}], sourceAnchors=[])},
            by_kind={"VerificationObligation": [dict(id=f"OB-{i:03}", requirementId="REQ-ONE",
                acceptanceId="AC-1", profileId="default", applicability="applicable",
                viewpoint="FUNCTIONAL", condition="condition") for i in range(75)]})
        task, ranges = prepare_pattern_task(model, "TASK-ONE", ["REQ-ONE"])
        provider = ProviderSpec("MODEL-B", "local", frozenset({"propose_pattern"}),
                                500_000, frozenset({"internal"}), is_local=True)
        plan = TaskRouter().plan(task, [provider])
        state = serve.State.__new__(serve.State)
        state.task_dispatch_budget = None
        state.ai_work_policy = None
        state.task_lock, state.task_slots = Lock(), BoundedSemaphore(1)
        state.task_slots.acquire()
        state.task_jobs = {"JOB": {"state": "queued", "totalUnits": len(plan.assignments)}}
        state.task_adapters, state.local_adapter_locks = {"MODEL-B": object()}, {}
        state.task_providers = (provider,)
        state.provider_slots = {}
        state.provider_load_lock, state.provider_load = Lock(), {}
        state.external_send_enabled = False
        state.task_dispatch_budget = None  # The provider call is replaced below, so nothing is dispatched.
        # Provider calls are only allowed while the planned snapshot is current.
        state.versions = (SimpleNamespace(snapshot_id=model.snapshot_id),)
        def execute(_model, _task, _plan, assignment, reader, _adapter, **kwargs):
            context = json.loads(reader(assignment.slices[0]))
            ids = [ob["obligationId"] for req in context["requirements"] for ob in req["obligations"]]
            return {"proposals": [{"id": "AI-VP-" + ids[0], "expected": [{"obligationRefs": ids}]}],
                    "unresolved": [], "searchedArtifactIds": ["ART-VERIF-CONTEXT"]}
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["completedUnits"], 2)
        self.assertEqual(job["data"]["obligationCoverage"],
                         {"total": 75, "covered": 75, "uncoveredObligationIds": [], "unplannedRequirementIds": [],
                          "batchStart": 0, "totalBatches": 2, "nextBatchStart": None})

    def test_large_obligations_and_unrelated_patterns(self):
        obligations = [dict(id=f"OB-{i:03}", requirementId="REQ-ONE", acceptanceId="AC-1",
                            profileId="default", applicability="applicable", viewpoint="FUNCTIONAL",
                            condition="condition") for i in range(75)]
        model = SimpleNamespace(config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default",
            records={"REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                applicability={"profiles": ["default"]}, acceptance=[{"id": "AC-1"}], sourceAnchors=[])},
            by_kind={"VerificationObligation": obligations,
                "VerificationPattern": [dict(id=f"VP-{i}", title="Other", profiles=["default"],
                                              requirements=["REQ-OTHER"]) for i in range(1000)]})
        task, ranges = prepare_pattern_task(model, "TASK-ONE", ["REQ-ONE"])
        contexts = [json.loads(payload) for payload in ranges.values()]
        self.assertEqual([len(c["requirements"][0]["obligations"]) for c in contexts], [50, 25])
        self.assertTrue(all(c["existingPatterns"] == [] for c in contexts))
        first_size = len(next(iter(ranges.values())))
        first, page = prepare_pattern_task(model, "TASK-PAGE", ["REQ-ONE"], max_context_bytes=first_size)
        self.assertEqual(json.loads(first.preamble)["nextBatchStart"], 1)
        second, remaining = prepare_pattern_task(model, "TASK-NEXT", ["REQ-ONE"],
                                                  max_context_bytes=first_size, batch_start=1)
        self.assertEqual(json.loads(second.preamble)["nextBatchStart"], None)
        self.assertEqual(list(page) + list(remaining), list(ranges))
        with self.assertRaises(ValueError):
            prepare_pattern_task(model, "TASK-BAD", ["REQ-ONE"], batch_start=True)
        provider = ProviderSpec("MODEL-B", "local", frozenset({"propose_pattern"}), 500_000,
                                frozenset({"internal"}), is_local=True)
        plan = TaskRouter().plan(task, [provider])
        self.assertEqual([len(a.slices) for a in plan.assignments], [1, 1])
        candidates = [{"expected": [{"obligationRefs": [ob["id"] for ob in obligations[:60]]}]}]
        coverage = pattern_obligation_coverage(ranges, candidates)
        self.assertEqual((coverage["total"], coverage["covered"]), (75, 60))
        self.assertEqual(coverage["uncoveredObligationIds"], [f"OB-{i:03}" for i in range(60, 75)])
        model.records["REQ-TWO"] = dict(model.records["REQ-ONE"])
        task, _ = prepare_pattern_task(model, "TASK-TWO", ["REQ-ONE", "REQ-TWO"])
        self.assertEqual(json.loads(task.preamble)["unplannedRequirementIds"], ["REQ-TWO"])


if __name__ == "__main__":
    unittest.main()

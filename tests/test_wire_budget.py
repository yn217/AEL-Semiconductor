import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version
from task_router import ProviderSpec, TaskRequest, TaskRouter, source_context_slices


class WireBudgetTest(unittest.TestCase):
    def test_escaped_rtl_splits_provider_batches(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'rtl.sv'
            path.write_bytes(b'"\\\\\n' * 2000)
            source = Source(path, version(path.stat()))
            context = source_context_slices('ART-RTL', source, max_slice_bytes=2000)
            task = TaskRequest('TASK-1', 'propose_rtl_links', 'PROJECT', 'snapshot', 'default', context.slices)
            provider = ProviderSpec('ASTRA', 'model', frozenset({task.kind}), 9000,
                                    frozenset({'internal'}), is_local=True)
            plan = TaskRouter(envelope_reserve=1000).plan(task, [provider])
            self.assertEqual(plan.status, 'queued')
            self.assertGreater(len(plan.assignments), 1)
            for assignment in plan.assignments:
                self.assertLessEqual(sum(s.planning_bytes for s in assignment.slices), 8000)

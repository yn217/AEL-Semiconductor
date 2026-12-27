import sys
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import task_router
from source_index import IndexCancelled


class RtlContextLimitsTest(unittest.TestCase):
    def model(self):
        return SimpleNamespace(records={
            'ART-RTL': dict(kind='Artifact', artifactKind='rtl'),
            'REQ': dict(kind='Requirement', statement='x' * (256 * 1024))},
            sources={'ART-RTL': SimpleNamespace(stamp=(0, 0, 100))}, profile='default')

    def test_oversized_requirements_stop_before_rtl_scan(self):
        with patch.object(task_router, '_cached_rtl_context') as scan:
            with self.assertRaisesRegex(ValueError, '256 KiB'):
                task_router.prepare_rtl_task(self.model(), 'ART-RTL', 'TASK', ['REQ'])
            scan.assert_not_called()

    def test_cancellation_precedes_context_work(self):
        cancel = Event()
        cancel.set()
        with self.assertRaises(IndexCancelled):
            task_router.prepare_rtl_task(self.model(), 'ART-RTL', 'TASK', ['REQ'], cancel_event=cancel)


if __name__ == '__main__':
    unittest.main()

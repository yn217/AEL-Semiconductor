import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class AsyncFifoFixtureTest(unittest.TestCase):
    def test_draft_fixture_resolves_without_claiming_approval(self):
        result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/async_fifo',
                                 '--format', 'json', 'check'], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['summary']['blocking'], 0)
        self.assertEqual(report['summary']['errors'], 0)
        self.assertFalse(report['complete'])
        warnings = {(d['entityId'], d['message']) for d in report['diagnostics']}
        for number in range(1, 8):
            for relation in ('implemented_by', 'verified_by'):
                self.assertIn((f'REQ-AF-{number:03d}', 'Only candidates for ' + relation), warnings)

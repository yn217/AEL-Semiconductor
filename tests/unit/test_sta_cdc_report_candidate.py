import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from sael.analysis.sta_cdc_report_candidate import inspect


class ReportCandidateTest(unittest.TestCase):
    def test_local_fixed_reports_and_unsupported_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = b'slack (VIOLATED) -0.12\nsource danger.tcl\n'
            (root / 'timing.rpt').write_bytes(raw)
            meta = dict(tool='PrimeTime', toolVersion='fixture-v1', conditionsDigest='C',
                        snapshotId='S', profileId='P', sha256=hashlib.sha256(raw).hexdigest(),
                        format='primetime-slack-subset')
            (root / 'metadata.json').write_text(json.dumps(meta), encoding='utf-8')
            result = subprocess.run([sys.executable, '-m', 'sael.analysis.sta_cdc_report_candidate',
                                     str(root), 'timing.rpt', str(root / 'metadata.json')], cwd=ROOT / 'src',
                                    capture_output=True, text=True, check=True)
            report = json.loads(result.stdout)
            self.assertEqual(report['rows'][0]['fields'], ['VIOLATED', '-0.12'])
            self.assertEqual(report['unsupportedLines'], [2])
            self.assertFalse(report['executionVerified'])
            with self.assertRaises(ValueError):
                inspect(root, '../timing.rpt', meta)
            with self.assertRaises(ValueError):
                inspect(root, 'timing.rpt', dict(meta, sha256='bad'))
            raw = b'Rule: CDC01 Severity: warning Message: crossing\n'
            (root / 'cdc.rpt').write_bytes(raw)
            report = inspect(root, 'cdc.rpt', dict(meta, format='cdc-rule-subset', sha256=hashlib.sha256(raw).hexdigest()))
            self.assertEqual(report['rows'][0]['fields'], ['CDC01', 'warning', 'crossing'])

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
from sael.analysis.sta_cdc_report_candidate import _parse


class ReportCandidateTest(unittest.TestCase):
    def test_partial_records_never_inherit_or_infer_units_or_waivers(self):
        _, unsupported, records = _parse(b'Startpoint: a\nEndpoint: b\nsource danger.tcl\nslack (MET) 5\n',
                                        'primetime-slack-subset', {})
        self.assertEqual(unsupported, [3])
        self.assertEqual(len(records), 2)
        self.assertIsNone(records[1]['startpoint'])
        self.assertIsNone(records[1]['slackNs'])
        self.assertIn('timeUnit', records[1]['missingFields'])
        _, _, records = _parse(b'Rule: R Severity: warning Message: crossing\nWaiver: none\n\n'
                                b'Rule: R2 Severity: error Message: reset\n', 'cdc-rule-subset', {})
        self.assertEqual(records[0]['waiver']['state'], 'none')
        self.assertEqual(records[1]['waiver']['state'], 'unknown')
        with self.assertRaises(ValueError):
            _parse(b'Startpoint: a\nEndpoint: b\nEndpoint: c\n', 'primetime-slack-subset', {})
        with self.assertRaises(ValueError):
            _parse(b'slack (MET) 1\n', 'primetime-slack-subset', {'timeUnit': 'cycles'})

    def test_path_and_crossing_context_is_bound_to_each_native_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meta = dict(tool='PrimeTime', toolVersion='fixture-v1', conditionsDigest='C',
                        snapshotId='S', profileId='P', format='primetime-slack-subset',
                        timeUnit='ps', mode='functional', corner='slow')
            raw = (b'Startpoint: top/a\nEndpoint: top/b\nPath Group: clk\nCheck Type: setup\n'
                   b'Launch Clock: clk_a\nCapture Clock: clk_b\nslack (VIOLATED) -120\n'
                   b'Startpoint: top/c\nslack (MET) 40\n')
            (root / 'sta.rpt').write_bytes(raw)
            report = inspect(root, 'sta.rpt', dict(meta, sha256=hashlib.sha256(raw).hexdigest()))
            first, second = report['records']
            self.assertEqual((first['startpoint'], first['endpoint'], first['checkType'], first['slackNs']),
                             ('top/a', 'top/b', 'setup', '-0.120'))
            self.assertEqual(first['fieldLines']['slack'], 7)
            self.assertEqual(first['provenance']['sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(first['provenance']['snapshotId'], 'S')
            self.assertEqual(first['mappingState'], 'unresolved')
            self.assertTrue(first['complete'])
            self.assertFalse(second['complete'])
            self.assertIsNone(second['endpoint'])
            self.assertFalse(report['executionVerified'])

            raw = (b'Rule: CDC01 Severity: warning Message: crossing\nSource: top/a\nDestination: top/b\n'
                   b'Source Domain: a\nDestination Domain: b\nCrossing: top/a -> top/b\n'
                   b'Waiver: W1\nWaiver Reason: reviewed exception\nWaiver Reviewer: engineer\n'
                   b'Waiver Expires: 2027-01-01\nRule: CDC02 Severity: error Message: reset\n')
            (root / 'cdc.rpt').write_bytes(raw)
            report = inspect(root, 'cdc.rpt', dict(meta, format='cdc-rule-subset',
                             sha256=hashlib.sha256(raw).hexdigest()))
            first, second = report['records']
            self.assertEqual((first['sourceDomain'], first['destinationDomain'], first['waiver']['id']), ('a', 'b', 'W1'))
            self.assertTrue(first['complete'])
            self.assertIsNone(second['source'])
            self.assertFalse(second['complete'])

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

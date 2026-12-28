import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import eda_report
from sael.core.sta_slack_import import normalize
from test_sta_cdc_text import setup
from test_eda_report import fake_model, measurement


class SlackImportTest(unittest.TestCase):
    def test_fixed_text_import_is_not_misclassified_as_supported_csv(self):
        model = fake_model([measurement(id='STA-TXT-L000007')], dict(name='fixture', version='1'))
        row = next(eda_report.rows(model))
        self.assertEqual(row['status'], 'informational')
        self.assertEqual(row['provenance']['capability'], 'unsupported')

    def test_pinned_path_binding_preserves_source_and_never_claims_wns(self):
        raw = ('Startpoint: top/a\nEndpoint: top/b\nPath Group: clk\nCheck Type: setup\n'
               'Launch Clock: clk_a\nCapture Clock: clk_b\nslack (VIOLATED) -120\n')
        with TemporaryDirectory() as tmp:
            root, model, template = setup(tmp, raw)
            req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                       and model.profile in r['applicability']['profiles'])
            request = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                sha256=model.sources['ART-CDC'].hash, tool='cdc-tool', toolVersion='2.1',
                format='primetime-slack-subset', timeUnit='ps', mode='functional', corner='slow',
                conditionsDigest='a'*64, bindings=[dict(slackLine=7, requirementId=req['id'], scope='top',
                    domain='clk_a', startpoint='top/a', endpoint='top/b', pathGroup='clk', checkType='setup',
                    launchClock='clk_a', captureClock='clk_b')])
            run, summary = normalize(model, template, 'ART-CDC', request)
            item = run['edaMeasurements'][0]
            self.assertEqual((item['metric'], item['value'], item['unit'], item['sourceLine']),
                             ('sta_setup_path_slack', -0.12, 'ns', 7))
            self.assertEqual(item['contentHash'], request['sha256'])
            self.assertTrue(eda_report.is_sta_text_measurement_id(item['id']))
            self.assertFalse(summary['executionVerified'])
            self.assertEqual((root / 'verif/cdc.rpt').read_text('utf8'), raw)
            for change in ({'sha256': '0'*64}, {'snapshotId': 'other'}, {'timeUnit': 'cycles'}):
                with self.assertRaises(ValueError):
                    normalize(model, template, 'ART-CDC', dict(request, **change))
            wrong = copy.deepcopy(request)
            wrong['bindings'][0]['endpoint'] = 'top/other'
            with self.assertRaises(ValueError):
                normalize(model, template, 'ART-CDC', wrong)
            duplicate = copy.deepcopy(request)
            duplicate['bindings'] *= 2
            with self.assertRaises(ValueError):
                normalize(model, template, 'ART-CDC', duplicate)

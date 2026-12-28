import copy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from sael.integration.sta_slack_review import candidate
from test_sta_cdc_text import setup


class StaReviewTest(unittest.TestCase):
    def test_explicit_candidate_is_unsaved_and_template_is_unchanged(self):
        raw = ('Startpoint: top/a\nEndpoint: top/b\nPath Group: clk\nCheck Type: setup\n'
               'Launch Clock: clk_a\nCapture Clock: clk_b\nslack (VIOLATED) -120\n')
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, raw)
            req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                       and model.profile in r['applicability']['profiles'])
            body = dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId='ART-CDC',
                template=json.loads(template.read_text('utf8')), request=dict(snapshotId=model.snapshot_id,
                profileId=model.profile, sha256=model.sources['ART-CDC'].hash, tool='cdc-tool', toolVersion='2.1',
                format='primetime-slack-subset', timeUnit='ps', mode='functional', corner='slow',
                conditionsDigest='a'*64, bindings=[dict(slackLine=7, requirementId=req['id'], scope='top',
                    domain='clk_a', startpoint='top/a', endpoint='top/b', pathGroup='clk', checkType='setup',
                    launchClock='clk_a', captureClock='clk_b')]))
            original = copy.deepcopy(body)
            result = candidate(model, body)
            self.assertEqual(body, original)
            self.assertFalse(result['saved'])
            self.assertFalse(result['approval'])
            self.assertFalse(result['executionVerified'])
            self.assertEqual(result['candidate']['lifecycle'], 'draft')
            self.assertEqual(result['candidate']['edaMeasurements'][0]['value'], -0.12)
            self.assertEqual(result['summary']['bindings'][0]['slackLine'], 7)
            for mutate in (lambda b: b.update(snapshotId='old'),
                           lambda b: b['template'].update(lifecycle='approved'),
                           lambda b: b['request']['bindings'][0].update(endpoint='other'),
                           lambda b: b['request'].update(sha256='0'*64)):
                bad = copy.deepcopy(body)
                mutate(bad)
                with self.assertRaises(ValueError):
                    candidate(model, bad)


if __name__ == '__main__':
    unittest.main()

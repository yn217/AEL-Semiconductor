import copy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from sael.integration.cdc_rule_review import candidate
from test_sta_cdc_text import setup


RAW = ('Rule: CDC01 Severity: warning Message: crossing\nSource: top/a\nDestination: top/b\n'
       'Source Domain: a\nDestination Domain: b\nCrossing: top/a -> top/b\nWaiver: W1\n'
       'Waiver Reason: reviewed exception\nWaiver Reviewer: engineer\nWaiver Expires: 2027-01-01\n')


def body_for(model, template, req):
    waiver = dict(id='W1', reason='reviewed exception', reviewer='engineer', expires='2027-01-01', state='reported')
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId='ART-CDC',
        template=json.loads(template.read_text('utf8')), request=dict(snapshotId=model.snapshot_id,
        profileId=model.profile, sha256=model.sources['ART-CDC'].hash, tool='cdc-tool', toolVersion='2.1',
        format='cdc-rule-subset', mode='functional', conditionsDigest='a'*64,
        bindings=[dict(startLine=1, requirementId=req['id'], rule='CDC01', source='top/a', destination='top/b',
                       sourceDomain='a', destinationDomain='b', crossing='top/a -> top/b', waiver=waiver)]))


class CdcReviewTest(unittest.TestCase):
    def test_explicit_crossing_preserves_reported_waiver_without_approval(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, RAW)
            req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                       and model.profile in r['applicability']['profiles'])
            body = body_for(model, template, req)
            original = copy.deepcopy(body)
            result = candidate(model, body)
            self.assertEqual(body, original)
            self.assertFalse(result['approval'])
            self.assertFalse(result['saved'])
            diag = result['candidate']['edaDiagnostics'][0]
            self.assertEqual((diag['category'], diag['resultKind'], diag['reportPointer']),
                             ('cdc', 'unknown', '/runs/0/results/0'))
            mapping = result['summary']['mappings'][0]
            self.assertEqual(mapping['waiver']['state'], 'reported')
            self.assertEqual(mapping['fieldLines']['waiverExpires'], 10)
            self.assertFalse(result['summary']['executionVerified'])
            for mutate in (lambda b: b['request']['bindings'][0].update(destination='wrong'),
                           lambda b: b['request']['bindings'][0]['waiver'].update(state='none'),
                           lambda b: b['request']['bindings'].append(b['request']['bindings'][0]),
                           lambda b: b['request']['bindings'][0].update(requirementId='UNKNOWN'),
                           lambda b: b['request'].update(sha256='0'*64),
                           lambda b: b['template'].update(lifecycle='approved')):
                bad = copy.deepcopy(body)
                mutate(bad)
                with self.assertRaises(ValueError):
                    candidate(model, bad)


if __name__ == '__main__':
    unittest.main()

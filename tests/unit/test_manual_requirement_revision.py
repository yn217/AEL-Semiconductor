import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews


class ManualRequirementRevision(unittest.TestCase):
    def test_revision_predecessor_cycle_is_reported_only_on_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'project',
                                   ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            ids = ['REQ-FIFO-001', 'REQ-FIFO-002', 'REQ-FIFO-004']
            for rid, prior in zip(ids, [ids[1], ids[0], ids[0]]):
                path = root / '.sael' / 'requirements' / (rid + '.json')
                record = json.loads(path.read_text(encoding='utf8'))
                record.setdefault('extensions', {})['manualDraft'] = {
                    'revises': dict(id=prior, revision=1, digest='0' * 64)}
                path.write_text(json.dumps(record), encoding='utf8')
            model = model_loader.load(root)
            cyclic = {d['entityId'] for d in model.diagnostics
                      if d['message'] == 'Requirement revision predecessor cycle'}
            self.assertEqual(cyclic, set(ids[:2]))

    def test_revision_keeps_original_and_binds_predecessor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'project',
                                   ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            model = model_loader.load(root)
            prior = model.records['REQ-FIFO-002']
            body = dict(expectedSnapshotId=model.snapshot_id, profileId=model.profile, artifactId='ART-SPEC',
                        contentHash=model.sources['ART-SPEC'].hash,
                        span=dict(startLine=1, startColumn=1, endLine=1, endColumn=5),
                        id='REQ-REVISION-TEST', revises=prior['id'], title='Revision draft', statement='Edited',
                        scope='leaf', parent=None, condition='default', reason='review',
                        acceptance=prior['acceptance'])
            api = json.loads((ROOT / 'contracts/api/openapi.json').read_text(encoding='utf8'))
            schema = api['paths']['/api/v1/manual-requirements']['post']['requestBody']['content']['application/json']['schema']
            Draft202012Validator(schema).validate(body)
            with self.assertRaises(reviews.Conflict):
                reviews.write_manual_requirement(model, dict(body, revises='REQ-MISSING'))
            with self.assertRaises(ValueError):
                reviews.write_manual_requirement(model, dict(body, revises=body['id']))
            reviews.write_manual_requirement(model, body)
            current = model_loader.load(root)
            self.assertEqual(current.records[prior['id']], prior)
            ref = current.records[body['id']]['extensions']['manualDraft']['revises']
            self.assertEqual(ref, dict(id=prior['id'], revision=prior['revision'], digest=model_loader.digest(prior)))
            draft_path = root / '.sael' / 'requirements' / body['id'] / (body['id'] + '.json')
            draft_bytes = draft_path.read_bytes()
            malformed = json.loads(draft_bytes)
            malformed['extensions']['manualDraft']['revises']['revision'] = True
            draft_path.write_text(json.dumps(malformed), encoding='utf8')
            invalid = model_loader.load(root)
            self.assertTrue(any(d['ruleId'] == 'REF-001' and d['entityId'] == body['id']
                                for d in invalid.diagnostics))
            draft_path.write_bytes(draft_bytes)
            prior_path = root / '.sael' / 'requirements' / (prior['id'] + '.json')
            changed = json.loads(prior_path.read_text(encoding='utf8'))
            changed['statement'] += ' Changed after revision.'
            prior_path.write_text(json.dumps(changed), encoding='utf8')
            reloaded = model_loader.load(root)
            self.assertTrue(any(d['ruleId'] == 'REV-001' and d['entityId'] == body['id']
                                for d in reloaded.diagnostics))

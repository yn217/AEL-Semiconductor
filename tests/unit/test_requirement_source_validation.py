import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader as loader


class RequirementSourceValidationTests(unittest.TestCase):
    def test_rtl_cannot_be_the_authoritative_specification(self):
        with tempfile.TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo')
            path = project / '.sael/requirements/REQ-FIFO-003.json'
            record = json.loads(path.read_text('utf8'))
            record['sourceAnchors'] = ['ANC-RTL-WR-ACCEPT']
            path.write_text(json.dumps(record, ensure_ascii=False), encoding='utf8')
            model = loader.load(project, dry_run=False)
            self.assertTrue(any(d['ruleId'] == 'REF-001' and d['entityId'] == record['id']
                                and 'not a specification artifact' in d['message'] for d in model.diagnostics))

    def test_pattern_requires_overlapping_requirement_profiles(self):
        class Checker:
            def __init__(self):
                self.errors = []

            def ref(self, owner, target, kind):
                return dict(kind='Requirement', applicability=dict(profiles=['other']))

            def report(self, rule, entity, message):
                self.errors.append((rule, entity, message))

        checker = Checker()
        loader.Model.check_pattern(checker, dict(id='VP', profiles=['default'], requirements=['REQ'], expected=[]))
        self.assertIn(('VP-001', 'VP', 'Requirement profile mismatch: REQ'), checker.errors)

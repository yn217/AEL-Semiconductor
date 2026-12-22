import copy
import json
from pathlib import Path
import sys
import tempfile
import shutil
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from m2_trace_map import DEFAULT, ROOT, validate


class M2TraceMapTest(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(DEFAULT.read_text(encoding='utf8'))

    def test_candidate_covers_policy_without_approving_it(self):
        result = validate(self.document)
        self.assertEqual(result['status'], 'candidate_pending_review')
        self.assertEqual(len(result['mappingDigest']), 64)

    def test_missing_duplicate_and_unknown_rows_are_rejected(self):
        for mutation in ('missing', 'duplicate', 'unknown', 'approved'):
            with self.subTest(mutation=mutation):
                document = copy.deepcopy(self.document)
                if mutation == 'missing':
                    document['rows'] = [r for r in document['rows'] if r['requirementId'] != 'PRD-024']
                elif mutation == 'duplicate':
                    document['rows'].append(document['rows'][0])
                elif mutation == 'unknown':
                    document['rows'][0]['acceptanceId'] = 'AT-999'
                else:
                    document['status'] = 'approved'
                with self.assertRaises(ValueError):
                    validate(document)

    def test_changed_source_requires_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in self.document['sources']:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            validate(self.document, root)
            target = root / self.document['sources'][0]
            target.write_bytes(target.read_bytes() + b'\nChanged requirement\n')
            with self.assertRaisesRegex(ValueError, 'Source document changed'):
                validate(self.document, root)

    def test_browser_acceptance_requires_its_source_and_mapping(self):
        document = copy.deepcopy(self.document)
        document['rows'] = [row for row in document['rows'] if row['acceptanceId'] != 'WEB-AT-06']
        with self.assertRaisesRegex(ValueError, 'WEB-AT-06'):
            validate(document)
        document = copy.deepcopy(self.document)
        name = 'docs/27-browser-workbench-runtime.md'
        document['sources'].remove(name)
        del document['sourceDigests'][name]
        with self.assertRaisesRegex(ValueError, 'WEB-AT-'):
            validate(document)

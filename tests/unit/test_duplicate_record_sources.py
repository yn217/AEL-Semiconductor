import shutil
import tempfile
import unittest
from pathlib import Path

from sael.source import model_loader

ROOT = Path(__file__).resolve().parents[2]


class DuplicateRecordSourcesTest(unittest.TestCase):
    def test_duplicate_is_rejected_and_both_source_paths_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            original = project / '.sael/requirements/REQ-FIFO-006.json'
            duplicate = project / '.sael/duplicate.json'
            shutil.copyfile(original, duplicate)
            model = model_loader.load(project)
            self.assertNotIn('REQ-FIFO-006', model.records)
            diagnostic = next(d for d in model.diagnostics
                              if d['ruleId'] == 'ID-001' and d['entityId'] == 'REQ-FIFO-006')
            self.assertEqual(diagnostic['sourcePaths'], ['.sael/duplicate.json', '.sael/requirements/REQ-FIFO-006.json'])
            self.assertTrue(diagnostic['blocking'])


if __name__ == '__main__':
    unittest.main()

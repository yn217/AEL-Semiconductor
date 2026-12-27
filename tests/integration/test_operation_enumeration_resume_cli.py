"""Exercise lost responses and restart at the operation enumeration CLI."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/unit'))
import model_loader
from test_combination_catalog import fixture


class OperationResumeCliTest(unittest.TestCase):
    def test_lost_page_response_does_not_advance_again(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            model = model_loader.load(project)
            _, entries, _, _ = fixture()
            anchors = [a['id'] for a in model.by_kind['Anchor'] if a['id'] in model.resolved]
            replacements = {'snap-fixture': model.snapshot_id, 'COMP-FIFO': 'CMP-FIFO',
                            'ANC-REQ-007': anchors[0], 'ANC-REQ-004': anchors[1]}

            def replace(value):
                if isinstance(value, str):
                    return replacements.get(value, value)
                if isinstance(value, list):
                    return [replace(v) for v in value]
                if isinstance(value, dict):
                    return {k: replace(v) for k, v in value.items()}
                return value

            path = project / 'analysis/catalog-resume.json'
            path.write_text(json.dumps(dict(catalog=replace(entries), cases=[])), encoding='utf8')
            command = [sys.executable, '-B', str(ROOT / 'sael.py'), '--project', str(project), '--format', 'json',
                       'combination-explore', '--input', 'analysis/catalog-resume.json', '--kind', 'ordered_pair',
                       '--all-operations', '--run-id', 'resume', '--size', '2']

            def call(*args):
                return subprocess.run(command + list(args), capture_output=True, text=True, encoding='utf8', timeout=60)

            # The first process commits, but its response never reaches the caller.
            lost = subprocess.run(command + ['--at-ordinal', '0'], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, text=True, encoding='utf8', timeout=60)
            self.assertEqual(lost.returncode, 0, lost.stderr)
            retry = call('--at-ordinal', '0')
            self.assertEqual(retry.returncode, 0, retry.stderr)
            replay = json.loads(retry.stdout)['data']
            self.assertTrue(replay['replayed'])
            self.assertEqual(replay['progress']['enumerated'], '2')
            self.assertEqual([r['ordinal'] for r in replay['page']['rows']], ['0', '1'])
            self.assertNotEqual(call('--at-ordinal', '1').returncode, 0)  # a partial page cannot fill a gap
            self.assertNotEqual(call('--at-ordinal', '02').returncode, 0)
            resumed = call('--at-ordinal', '2')
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            final = json.loads(resumed.stdout)['data']
            self.assertEqual(final['progress']['enumerated'], '4')
            self.assertTrue(final['progress']['exhausted'])
            again = call('--at-ordinal', '0')
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual(json.loads(again.stdout)['data']['page'], replay['page'])
            inspected = call('--inspect', '--start', '0')
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            self.assertEqual(json.loads(inspected.stdout)['data']['progress']['enumerated'], '4')


if __name__ == '__main__':
    unittest.main()

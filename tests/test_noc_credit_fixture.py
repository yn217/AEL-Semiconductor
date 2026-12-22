import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'examples/noc_credit'


def check():
    result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/noc_credit',
                             '--format', 'json', 'check'], cwd=ROOT,
                            capture_output=True, text=True, encoding='utf8', timeout=60)
    return json.loads(result.stdout)


class NocCreditFixtureTest(unittest.TestCase):
    def test_draft_records_resolve_without_claiming_approval(self):
        report = check()
        self.assertFalse(report['complete'])
        blocking = {(d['entityId'], d['message']) for d in report['diagnostics']
                    if d.get('severity') == 'error' or d['message'].startswith('Missing')}
        self.assertEqual(blocking, {('REQ-NOC-007', 'Missing implemented_by')})
        warnings = {(d['entityId'], d['message']) for d in report['diagnostics']}
        for number in range(1, 7):
            for relation in ('implemented_by', 'verified_by'):
                self.assertIn((f'REQ-NOC-{number:03d}', 'Only candidates for ' + relation), warnings)

    def test_every_pattern_is_traced_and_realized_in_the_bench(self):
        for number in range(1, 12):
            pattern = f'VP-NOC-{number:02d}'
            self.assertTrue((PROJECT / '.sael/patterns' / (pattern + '.json')).exists(), pattern)
            self.assertTrue((PROJECT / '.sael/traces' / f'TR-TEST-{number:02d}.json').exists(), pattern)

    def test_anchors_match_current_source_text(self):
        artifacts = {}
        for path in (PROJECT / '.sael/artifacts').glob('*.json'):
            record = json.loads(path.read_text(encoding='utf8'))
            artifacts[record['id']] = record
        for path in (PROJECT / '.sael/anchors').glob('*.json'):
            anchor = json.loads(path.read_text(encoding='utf8'))
            artifact = artifacts[anchor['artifact']]
            data = (PROJECT / artifact['path']).read_bytes()
            self.assertEqual(sha256(data).hexdigest(), anchor['snapshot']['contentHash'], anchor['id'])
            span = anchor['snapshot']['span']
            lines = data.decode('utf8').replace('\r\n', '\n').split('\n')
            first, last = span['startLine'] - 1, span['endLine'] - 1
            if first == last:
                text = lines[first][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                text = '\n'.join([lines[first][span['startColumn'] - 1:]] + lines[first + 1:last]
                                 + [lines[last][:span['endColumn'] - 1]])
            self.assertEqual(sha256(text.encode()).hexdigest(), anchor['locator']['textHash'], anchor['id'])


if __name__ == '__main__':
    unittest.main()

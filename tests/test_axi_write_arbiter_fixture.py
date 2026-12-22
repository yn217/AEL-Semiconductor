from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'examples/axi_write_arbiter'


def records(folder):
    return {p.stem: json.loads(p.read_text('utf8')) for p in (BASE / '.sael' / folder).glob('*.json')}


class AxiWriteArbiterFixtureTest(unittest.TestCase):
    def test_draft_fixture_resolves_without_claiming_approval(self):
        result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/axi_write_arbiter',
                                 '--format', 'json', 'check'], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['summary']['blocking'], 0)
        self.assertEqual(report['summary']['errors'], 0)
        self.assertFalse(report['complete'])
        warnings = {(d['entityId'], d['message']) for d in report['diagnostics']}
        for number in range(1, 8):
            for relation in ('implemented_by', 'verified_by'):
                self.assertIn((f'REQ-AWA-{number:03d}', 'Only candidates for ' + relation), warnings)

    def test_anchors_match_current_sources(self):
        arts = records('artifacts')
        for anchor in records('anchors').values():
            art = arts[anchor['artifact']]
            data = (BASE / art['path']).read_bytes()
            self.assertEqual(anchor['snapshot']['contentHash'], sha256(data).hexdigest(), anchor['id'])
            span = anchor['snapshot']['span']
            lines = (BASE / art['path']).read_text('utf8').split('\n')
            if span['startLine'] == span['endLine']:
                text = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                text = '\n'.join([lines[span['startLine'] - 1][span['startColumn'] - 1:]]
                                 + lines[span['startLine']:span['endLine'] - 1]
                                 + [lines[span['endLine'] - 1][:span['endColumn'] - 1]])
            self.assertEqual(sha256(text.encode()).hexdigest(), anchor['locator']['textHash'], anchor['id'])

    def test_requirement_rtl_sva_pattern_chain(self):
        traces = records('traces').values()
        patterns = records('patterns')
        self.assertEqual(sorted(patterns), [f'VP-AWA-{n:02d}' for n in range(1, 11)])
        for n in range(1, 8):
            req = f'REQ-AWA-{n:03d}'
            kinds = {(t['relation'], t['to']['id'][:3]) for t in traces if t['from']['id'] == req}
            self.assertIn(('implemented_by', 'ART'), kinds)
            self.assertIn(('verified_by', 'ART'), kinds)
            self.assertIn(('verified_by', 'VP-'), kinds)
        for pattern in patterns.values():
            for cp in pattern['expected']:
                for ob in cp['obligationRefs']:
                    self.assertIn(ob, records('obligations'))

    def test_stall_hold_patterns_reach_sva(self):
        traces = {t['id']: t for t in records('traces').values()}
        # FX-04: READY-low hold conditions map to the hold assertions.
        aw_hold = {a['anchorId'] for a in traces['TR-SVA-002']['anchors']}
        w_hold = {a['anchorId'] for a in traces['TR-SVA-004']['anchors']}
        anchors = records('anchors')
        self.assertTrue(anchors[next(iter(aw_hold))]['locator']['textHash'])
        self.assertEqual(len(aw_hold), 1)
        self.assertEqual(len(w_hold), 1)
        self.assertEqual(records('patterns')['VP-AWA-02']['requirements'], ['REQ-AWA-002'])
        self.assertEqual(records('patterns')['VP-AWA-05']['requirements'], ['REQ-AWA-004'])


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / 'examples/l2_mshr'


def load(folder):
    return {p.stem: json.loads(p.read_text(encoding='utf8')) for p in (EX / '.sael' / folder).glob('*.json')}


class L2MshrFixtureTest(unittest.TestCase):
    def test_draft_fixture_resolves_without_claiming_approval(self):
        result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/l2_mshr',
                                 '--format', 'json', 'check'], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf8', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['summary']['blocking'], 0)
        self.assertEqual(report['summary']['errors'], 0)
        self.assertFalse(report['complete'])

    def test_anchors_match_current_source_and_stay_draft(self):
        from hashlib import sha256
        artifacts, anchors = load('artifacts'), load('anchors')
        for record in artifacts.values():
            self.assertEqual(record['contentHash'], sha256((EX / record['path']).read_bytes()).hexdigest())
            self.assertEqual(record['lifecycle'], 'draft')
        for record in anchors.values():
            path = EX / artifacts[record['artifact']]['path']
            lines = path.read_text(encoding='utf8').split('\n')
            span = record['snapshot']['span']
            if span['startLine'] == span['endLine']:
                fragment = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                fragment = '\n'.join([lines[span['startLine'] - 1][span['startColumn'] - 1:]]
                                     + lines[span['startLine']:span['endLine'] - 1]
                                     + [lines[span['endLine'] - 1][:span['endColumn'] - 1]])
            self.assertEqual(sha256(fragment.encode()).hexdigest(), record['locator']['textHash'], record['id'])

    def test_merge_with_full_table_and_waiter_full_stall_are_distinct(self):
        # FX-06: REQ-MSHR-003 merge is independent of FREE entries; its RTL
        # anchor is the can_merge range, not the allocation range.
        anchors, traces = load('anchors'), load('traces')
        merge = traces['TR-RTL-003-REQ']
        alloc = traces['TR-RTL-002-REQ']
        merge_ids = {a['anchorId'] for a in merge['anchors']}
        alloc_ids = {a['anchorId'] for a in alloc['anchors']}
        self.assertFalse(merge_ids & alloc_ids)
        text = (EX / 'rtl/l2_mshr_req_ctrl.sv').read_text(encoding='utf8').split('\n')
        covered = ''
        for aid in merge_ids:
            s = anchors[aid]['snapshot']['span']
            covered += text[s['startLine'] - 1]
        self.assertIn('can_merge', covered)
        self.assertNotIn('free_any', covered)

    def test_fx05_requirements_span_multiple_modules(self):
        traces = load('traces')
        for req in ('REQ-MSHR-002', 'REQ-MSHR-005', 'REQ-MSHR-006'):
            targets = {t['to']['id'] for t in traces.values()
                       if t['from']['id'] == req and t['relation'] == 'implemented_by'}
            self.assertGreaterEqual(len(targets), 2, req)

    def test_no_execution_evidence_is_registered(self):
        self.assertFalse((EX / '.sael/evidence').exists())
        self.assertFalse((EX / '.sael/runs').exists())


if __name__ == '__main__':
    unittest.main()

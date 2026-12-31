import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from sael.analysis.chiplet_coherency_boundary import compare, TOPICS


def fixture():
    pin = dict(snapshotId='S1', profileId='P1')
    def side(prefix):
        return dict(pin, **{topic: dict(ruleId=prefix + topic, anchor=prefix + '/spec',
                                        contractKey=topic + ':explicit-v1', scopeRef='bridge0',
                                        reviewState='approved', definition=dict(rule=topic, assumption='v1'))
                            for topic in TOPICS})
    return dict(pin, boundaries=[dict(id='bridge0', chiplet=side('D-'), coherency=side('C-'))])


class BoundaryTest(unittest.TestCase):
    def test_cli_matches_and_detects_conflict_or_stale(self):
        doc = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'boundary.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            result = subprocess.run([sys.executable, '-m', 'sael.analysis.chiplet_coherency_boundary', str(path)],
                                    cwd=ROOT / 'src', text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)['status'], 'match')
        doc['boundaries'][0]['coherency']['ordering']['definition']['rule'] = 'relaxed'
        self.assertEqual(compare(doc)['status'], 'conflict')
        doc['boundaries'][0]['coherency']['snapshotId'] = 'old'
        self.assertEqual(compare(doc)['status'], 'unknown')

    def test_missing_anchor_does_not_match(self):
        doc = fixture()
        del doc['boundaries'][0]['chiplet']['reset']['anchor']
        self.assertEqual(compare(doc)['rows'][1]['status'], 'unknown')

    def test_same_key_cannot_hide_unapproved_or_different_contract(self):
        doc = fixture()
        side = doc['boundaries'][0]['coherency']['ordering']
        side['reviewState'] = 'proposed'
        self.assertEqual(compare(doc)['rows'][0]['status'], 'unknown')
        side['reviewState'] = 'approved'
        side['definition']['assumption'] = 'different'
        self.assertEqual(compare(doc)['rows'][0]['status'], 'conflict')
        side['definition']['assumption'] = 'v1'
        side['contractKey'] = 'alias'
        self.assertEqual(compare(doc)['rows'][0]['status'], 'match')

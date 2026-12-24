from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from interaction_record import build_phase_record, save_phase_record

SAVED = ROOT / 'tests/contracts/interaction-phase-record.json'
PREVIEW = ROOT / 'examples/sync_fifo/analysis/interaction-preview.json'


def model_for(root):
    return SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})


class PhaseRecordTest(unittest.TestCase):
    def test_saved_record_matches_the_registered_table(self):
        record = build_phase_record(model_for(ROOT / 'examples/sync_fifo'))
        self.assertEqual(record, json.loads(SAVED.read_text(encoding='utf8')))
        source = json.loads(PREVIEW.read_text(encoding='utf8'))
        self.assertEqual([c['caseId'] for c in record['cases']], sorted(c['id'] for c in source['cases']))
        for case in record['cases']:
            self.assertTrue(case['cells'])
            self.assertTrue(all(c['phase'] in ('pre', 'sample', 'post') for c in case['cells']))
        self.assertEqual((record['rtlExecution'], record['browserExecution']), ('not_run', 'not_run'))

    def test_cells_are_ordered_by_edge_then_phase(self):
        record = build_phase_record(model_for(ROOT / 'examples/sync_fifo'))
        order = {'pre': 0, 'sample': 1, 'post': 2}
        for case in record['cases']:
            keys = [(c['edge'], order[c['phase']]) for c in case['cells']]
            self.assertEqual(keys, sorted(keys))

    def test_save_writes_a_readable_copy_and_refuses_execution_claims(self):
        record = build_phase_record(model_for(ROOT / 'examples/sync_fifo'))
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'record.json'
            save_phase_record(record, target)
            self.assertEqual(json.loads(target.read_text(encoding='utf8')), record)
            for key in ('rtlExecution', 'browserExecution'):
                with self.assertRaises(ValueError):
                    save_phase_record(dict(record, **{key: 'pass'}), Path(folder) / 'bad.json')
            self.assertFalse((Path(folder) / 'bad.json').exists())

    def test_invalid_phase_in_the_table_is_rejected(self):
        data = json.loads(PREVIEW.read_text(encoding='utf8'))
        data['cases'][0]['expectations'][0]['phase'] = 'later'
        with TemporaryDirectory() as folder:
            (Path(folder) / 'analysis').mkdir()
            (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            with self.assertRaises(ValueError):
                build_phase_record(model_for(Path(folder).resolve()))


if __name__ == '__main__':
    unittest.main()

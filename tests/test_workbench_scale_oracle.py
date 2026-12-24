import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from workbench_scale import source_oracle, reverse_oracle, range_oracle, link_oracle


class SourceOracleTests(unittest.TestCase):
    def test_link_oracle_keeps_trace_identity_for_shared_anchor(self):
        with TemporaryDirectory() as folder:
            traces = Path(folder) / '.sael' / 'traces'
            traces.mkdir(parents=True)
            rows = [{'id': tid, 'from': {'id': rid}, 'anchors': [{'anchorId': 'A'}]}
                    for tid, rid in [('T1', 'R'), ('T2', 'R'), ('T3', 'OTHER')]]
            (traces / 'bundle.json').write_text(json.dumps({'records': rows}), encoding='utf8')
            self.assertEqual(link_oracle(folder, ['R', 'NONE']),
                             {'R': {'T1': {'A'}, 'T2': {'A'}}, 'NONE': {}})

    def test_range_oracle_uses_artifact_and_half_open_spans(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / '.sael'
            (root / 'traces').mkdir(parents=True)
            (root / 'anchors').mkdir()
            trace = {'from': {'id': 'REQ'}, 'to': {'id': 'ART-SCALE-RTL'},
                     'anchors': [{'anchorId': 'A'}]}
            anchor = {'id': 'A', 'artifact': 'ART-SCALE-RTL', 'snapshot': {'span':
                      dict(startLine=2, startColumn=3, endLine=3, endColumn=1)}}
            (root / 'traces' / 't.json').write_text(json.dumps(trace), encoding='utf8')
            (root / 'anchors' / 'a.json').write_text(json.dumps(anchor), encoding='utf8')
            result = range_oracle(folder, {('REQ', 2), ('REQ', 3)})
            self.assertEqual(result['REQ', 2], [('A', 'ART-SCALE-RTL', (2, 3, 3, 1))])
            self.assertEqual(result['REQ', 3], [])

    def test_reverse_oracle_reads_individual_and_bundle_records(self):
        with TemporaryDirectory() as folder:
            traces = Path(folder) / '.sael' / 'traces'
            traces.mkdir(parents=True)
            def trace(owner, anchor):
                return {'from': {'id': owner}, 'anchors': [{'anchorId': anchor}]}
            (traces / 'one.json').write_text(json.dumps(trace('REQ-B', 'A')), encoding='utf8')
            (traces / 'bundle.json').write_text(json.dumps({'records': [trace('REQ-A', 'A'),
                trace('REQ-A', 'A'), trace('REQ-C', 'B')]}), encoding='utf8')
            self.assertEqual(reverse_oracle(folder, ['A', 'missing']), {'A': ['REQ-A', 'REQ-B'], 'missing': []})

    def test_unicode_crlf_overlaps_and_final_line(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes('先頭\r\nsecond\r\n末尾'.encode('utf8'))
            source = open_source(path)
            expected = source_oracle(source, [1, 2, 3], size=2)
            self.assertEqual(expected, {1: ['先頭', 'second'], 2: ['second', '末尾'], 3: ['末尾']})
            for first, lines in expected.items():
                self.assertEqual(source.read(first, 2), lines)

    def test_invalid_window(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'line\n')
            source = open_source(path)
            with self.assertRaises(ValueError):
                source_oracle(source, [0])

    def test_final_empty_coordinate(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            for raw in (b'', b'line\n', b'line\r\n'):
                path.write_bytes(raw)
                source = open_source(path)
                self.assertEqual(source_oracle(source, [source.lines])[source.lines], [''])


if __name__ == '__main__':
    unittest.main()

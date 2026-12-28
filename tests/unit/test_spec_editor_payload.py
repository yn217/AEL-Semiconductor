import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import spec_editor_payload as payload


class PayloadTest(unittest.TestCase):
    def test_impact_is_scoped_to_the_selected_anchor(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'spec.md'
            raw = b'one\ntwo\n'
            path.write_bytes(raw)
            source = SimpleNamespace(path=path, stamp=(0, 0, len(raw)), hash=hashlib.sha256(raw).hexdigest(),
                                     check=lambda stream: None)
            records = {'A': dict(kind='Artifact', artifactKind='spec'),
                       'AN1': dict(kind='Anchor', artifact='A'), 'AN2': dict(kind='Anchor', artifact='A'),
                       'R1': dict(id='R1', kind='Requirement', title='Write', statement='Accept writes',
                                  applicability=dict(profiles=['P']), sourceAnchors=['AN1']),
                       'R2': dict(id='R2', kind='Requirement', sourceAnchors=['AN2']),
                       'P2': dict(id='P2', kind='VerificationPattern', sourceAnchors=['AN2'])}
            spans = {key: dict(startLine=n, startColumn=1, endLine=n, endColumn=4)
                     for n, key in enumerate(('AN1', 'AN2'), 1)}
            model = SimpleNamespace(records=records, sources={'A': source}, stale=set(), resolved=set(spans),
                                    anchor_spans=spans, snapshot_id='S', profile='P')
            result = payload.read_payload(model, 'A')
            self.assertEqual(result['elements'][0]['impact'],
                             dict(requirements=['R1'], anchors=['AN1'], patterns=[]))
            self.assertEqual(result['elements'][0]['relatedRequirements'][0]['statement'], 'Accept writes')
            self.assertEqual(result['elements'][1]['impact'],
                             dict(requirements=['R2'], anchors=['AN2'], patterns=['P2']))

    def test_exact_utf8_crlf_anchors_and_stale_source(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'spec.md'
            raw = '日本\r\n次の章\r\n'.encode()
            path.write_bytes(raw)
            source = SimpleNamespace(path=path, stamp=(0, 0, len(raw)), hash=hashlib.sha256(raw).hexdigest(),
                                     check=lambda stream: None)
            records = {'A': dict(kind='Artifact', artifactKind='spec'),
                       'AN': dict(kind='Anchor', artifact='A'),
                       'REQ': dict(id='REQ', kind='Requirement', sourceAnchors=['AN'])}
            model = SimpleNamespace(records=records, sources={'A': source}, stale=set(), resolved={'AN'},
                                    anchor_spans={'AN': dict(startLine=2, startColumn=1, endLine=2, endColumn=4)},
                                    snapshot_id='S', profile='P')
            result = payload.read_payload(model, 'A')
            element = result['elements'][0]
            self.assertEqual(element['text'], '次の章')
            self.assertEqual(element['sourceMap']['byteSpan'], {'start': 8, 'end': 17})
            self.assertEqual(element['sourceMap']['digest'], hashlib.sha256('次の章'.encode()).hexdigest())
            self.assertEqual(result['impact']['requirements'], ['REQ'])
            model.stale.add('A')
            with self.assertRaisesRegex(ValueError, 'stale'):
                payload.read_payload(model, 'A')
            model.stale.clear()
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'digest changed'):
                payload.read_payload(model, 'A')

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import spec_editor_payload as payload


class PayloadTest(unittest.TestCase):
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

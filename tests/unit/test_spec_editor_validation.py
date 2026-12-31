import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sael.source import spec_editor_session, spec_editor_validation
from sael.source.source_index import open_source


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class SpecEditorValidation(unittest.TestCase):
    def test_pinned_anchor_bytes_and_versions(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'spec.md'
            raw = '日本語\n次章\n'.encode()
            path.write_bytes(raw)
            source = open_source(path)
            model = SimpleNamespace(snapshot_id='S', profile='P', stale=set(), sources={'A': source},
                records={'A': dict(kind='Artifact', artifactKind='spec'),
                         'N': dict(kind='Anchor', artifact='A')}, resolved={'N'},
                anchor_spans={'N': dict(startLine=1, startColumn=1, endLine=1, endColumn=4)})
            op = dict(id='draft:op', kind='replace_span', targetAnchorRef='N',
                      expectedOldDigest=digest(raw[:9]), range=dict(start=0, end=9),
                      replacement='変更', affectedEntityRefs=[])
            draft = dict(draftId='draft:d', artifactId='A', baseSnapshotId='S', baseDigest=source.hash,
                         revision=1, operations=[op], diagnostics=[], status='dirty')
            validate = lambda **kw: spec_editor_validation.validate_draft(model, draft, profile_id=kw.get('profile', 'P'))
            self.assertEqual(validate()['state'], 'valid')
            self.assertEqual(validate(profile='other')['state'], 'conflict')
            draft['baseSnapshotId'] = 'old'
            self.assertEqual(validate()['state'], 'conflict')
            draft['baseSnapshotId'] = 'S'
            op['range'] = dict(start=1, end=3)
            self.assertEqual(validate()['diagnostics'][0]['code'], 'utf8_boundary')
            op['range'] = dict(start=0, end=3)
            op['expectedOldDigest'] = digest(raw[:3])
            self.assertEqual(validate()['state'], 'valid')
            op['targetAnchorRef'] = 'other'
            self.assertEqual(validate()['diagnostics'][0]['code'], 'anchor_unresolved')
            self.assertEqual(path.read_bytes(), raw)

    def test_sidecar_cannot_be_silently_applied_as_source(self):
        op = dict(id='draft:op', kind='sidecar_update', targetAnchorRef='N',
                  expectedOldDigest=digest(b'x'), affectedEntityRefs=[])
        with self.assertRaises(spec_editor_session.DraftRejected) as caught:
            spec_editor_session.apply_operations(b'x', [op])
        self.assertEqual(caught.exception.diagnostics[0]['code'], 'sidecar_not_source_edit')

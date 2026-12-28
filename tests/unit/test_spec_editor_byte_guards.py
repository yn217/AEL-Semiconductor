import hashlib
import unittest

import spec_editor_model as model
import spec_editor_session as session


def op(start, end, old):
    return dict(id='draft:1', kind='replace_span', targetAnchorRef='A1',
                expectedOldDigest=hashlib.sha256(old).hexdigest(), affectedEntityRefs=['REQ1'],
                range=dict(start=start, end=end), replacement='変更')


class ByteGuards(unittest.TestCase):
    def test_batch_assembly_preserves_adjacent_edit_order(self):
        source = b'abcdef'
        a = dict(op(0, 2, b'ab'), kind='insert_after', replacement='X')
        b = dict(op(2, 4, b'cd'), id='draft:2', kind='insert_before', replacement='Y')
        c = dict(op(4, 6, b'ef'), id='draft:3', replacement='Z')
        self.assertEqual(session.apply_operations(source, [a, b, c]), b'abYXcdZ')
        self.assertEqual(source, b'abcdef')

    def test_utf8_boundaries_and_original_unchanged(self):
        source = '日本語'.encode()
        self.assertEqual(session.apply_operations(source, [op(0, 3, source[:3])]).decode(), '変更本語')
        with self.assertRaises(session.DraftRejected) as caught:
            session.apply_operations(source, [op(1, 3, source[1:3])])
        self.assertEqual(caught.exception.diagnostics[0]['code'], 'utf8_boundary')
        self.assertEqual(source.decode(), '日本語')

    def test_duplicate_insertions_and_malformed_draft(self):
        a = dict(id='draft:1', kind='insert_before', targetAnchorRef='A1', expectedOldDigest='a' * 64,
                 affectedEntityRefs=[], range=dict(start=0, end=0), replacement='x')
        b = dict(a, id='draft:2')
        self.assertEqual(model.check_overlaps([a, b])[0]['code'], 'range_overlap')
        draft = dict(draftId='draft:1', artifactId='A', baseSnapshotId='S', baseDigest='a' * 64,
                     revision=0, operations=[dict(a, id=[], kind=[])], diagnostics=[], status=[])
        self.assertTrue(model.check_draft(draft))
        self.assertEqual(model.check_base_version(draft, 'S', 'a' * 64)['state'], 'unknown')

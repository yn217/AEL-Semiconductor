import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_identity_import import structure_elements


class StructureIdentityTests(unittest.TestCase):
    def manifest(self):
        def item(local, kind, **fields):
            return dict(localId=local, kind=kind, locator={'kind': 'pdf', 'page': 1}, **fields)
        return dict(revisionId='A', elements=[
            item('H', 'TABLE_CELL', text='Condition'),
            item('N', 'FOOTNOTE', text='Except reset'),
            item('R', 'TABLE_ROW', contextRefs=['H', 'N']),
            item('C', 'TABLE_CELL', text='1', parentLocalId='R', rowSpan=1, colSpan=1),
            item('F', 'FIGURE', text='Timing', imageHash='image-a'),
            item('U', 'FIGURE', text='Unparsed image'),
        ])

    def test_context_changes_without_local_id_or_position_dependency(self):
        manifest = self.manifest()
        before = {e['local_id']: e for e in structure_elements(manifest)}
        changed = copy.deepcopy(manifest)
        changed['elements'][1]['text'] = 'Except reset and flush'
        changed['elements'][3]['colSpan'] = 2
        after = {e['local_id']: e for e in structure_elements(changed)}
        self.assertEqual(before['C']['content_hash'], after['C']['content_hash'])
        self.assertNotEqual(before['C']['context_hash'], after['C']['context_hash'])
        moved = copy.deepcopy(manifest)
        for item in moved['elements']:
            item['locator']['page'] = 9
        relocated = {e['local_id']: e for e in structure_elements(moved)}
        self.assertEqual(before['C']['context_hash'], relocated['C']['context_hash'])

    def test_figure_requires_image_evidence_and_tracks_caption(self):
        manifest = self.manifest()
        before = {e['local_id']: e for e in structure_elements(manifest)}
        manifest['revisionId'] = 'B'
        manifest['elements'][4]['text'] = 'Changed caption'
        after = {e['local_id']: e for e in structure_elements(manifest)}
        self.assertEqual(before['F']['content_hash'], after['F']['content_hash'])
        self.assertNotEqual(before['F']['context_hash'], after['F']['context_hash'])
        self.assertNotEqual(before['U']['content_hash'], after['U']['content_hash'])


if __name__ == '__main__':
    unittest.main()

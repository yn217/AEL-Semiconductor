"""Common IR record checks shared by the store and candidate schema."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semiconductor_ir import IRStore, IRError, validate_record, validate_records


def record():
    return dict(id='node-1', kind='DesignUnit', layer='syntax', snapshotId='snap-1', profileId='default',
                origin=dict(adapter='test', version='1', inputDigest='a' * 64,
                            sourceSpans=[dict(artifactId='rtl', start=0, end=5)]),
                quality='complete', diagnosticRefs=[])


class CommonRecordTest(unittest.TestCase):
    def test_invalid_shapes_do_not_enter_reference_lookup(self):
        bad = record()
        bad['diagnosticRefs'] = [['not-an-id']]
        bad_layer = record()
        bad_layer['layer'] = []
        problems = validate_records([bad, bad_layer, None, record()], {})
        self.assertTrue(any(rule == 'IR-FORM' for rule, _ in problems))

    def test_invalid_common_fields_rejected_by_store_and_schema(self):
        for field, value in (('id', 'bad id'), ('snapshotId', 'bad snapshot'),
                             ('diagnosticRefs', None), ('diagnosticRefs', ['bad id']),
                             ('diagnosticRefs', ['D', 'D'])):
            node = record()
            node[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(IRError):
                    IRStore().add(node)
                self.assertTrue(validate_record(node))

    def test_generated_origin_requires_reason(self):
        node = record()
        node['origin']['sourceSpans'] = []
        with self.assertRaises(IRError):
            IRStore().add(node)
        node['origin']['generatedReason'] = 'derived connection'
        IRStore().add(node)

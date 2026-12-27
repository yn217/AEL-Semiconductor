import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semiconductor_ir import IRStore, IRError, candidate_schema


def syntax(snapshot, profile):
    return dict(id='unit', kind='DesignUnit', layer='syntax', snapshotId=snapshot, profileId=profile,
                origin=dict(adapter='parser', version='1', inputDigest='a' * 64,
                            sourceSpans=[dict(artifactId='A', start=0, end=1)]),
                quality='complete', diagnosticRefs=[])


def mapping(mid, target):
    return dict(id=mid, fromRef=dict(layer='intent', id='unit'), toRef=target, basis='structural')


class LayerOwnershipTest(unittest.TestCase):
    def setUp(self):
        self.store = IRStore()
        self.store.add(dict(id='unit', kind='DesignUnit', layer='intent', specVersion='1', basis='spec',
                            name='unit', unitKind='module', declarationRefs=[], parameterRefs=[], portRefs=[]))
        self.store.add(syntax('s1', 'p1'))

    def test_mapping_remains_pinned_when_another_version_arrives(self):
        self.store.add_mapping(mapping('m1', dict(layer='syntax', id='unit')))
        self.store.add(syntax('s2', 'p1'))
        self.assertEqual(self.store.get('syntax', 'unit', 's1', 'p1')['snapshotId'], 's1')
        self.assertEqual(self.store.mappings_for('syntax', 'unit', 's1', 'p1')[0]['id'], 'm1')
        self.assertEqual(self.store.mappings_for('syntax', 'unit', 's2', 'p1'), [])
        with self.assertRaises(IRError):
            self.store.mappings_for('syntax', 'unit')
        self.store.add_mapping(mapping('m2', dict(layer='syntax', id='unit', snapshotId='s2', profileId='p1')))
        self.assertEqual(self.store.mappings_for('syntax', 'unit', 's2', 'p1')[0]['id'], 'm2')
        self.assertEqual(self.store.mappings_for('intent', 'unit')[0]['functionalMatch'], 'unknown')

    def test_incomplete_or_wrong_scope_is_rejected(self):
        for target in (dict(layer='syntax', id='unit', snapshotId='s1'),
                       dict(layer='syntax', id='unit', snapshotId='s1', profileId='other'),
                       dict(layer='syntax', id='unit', extra=True)):
            with self.subTest(target), self.assertRaises(IRError):
                self.store.add_mapping(mapping('bad', target))
        with self.assertRaises(IRError):
            self.store.get('intent', 'unit', 's1', 'p1')

    def test_lookup_uses_indexes_without_scanning_records(self):
        self.store.add_mapping(mapping('m1', dict(layer='syntax', id='unit')))

        class NoScan(dict):
            def __iter__(self):
                raise AssertionError('unexpected full scan')

            def values(self):
                raise AssertionError('unexpected full scan')

        self.store._nodes = NoScan(self.store._nodes)
        self.store._mappings = NoScan(self.store._mappings)
        self.assertEqual(self.store.get('syntax', 'unit')['snapshotId'], 's1')
        self.assertEqual([m['id'] for m in self.store.mappings_for('syntax', 'unit')], ['m1'])

    def test_candidate_schema_accepts_only_complete_analysis_scope(self):
        schema = json.loads((ROOT / 'contracts/schemas/semiconductor-ir-candidate.schema.json').read_text('utf8'))
        self.assertEqual(schema, candidate_schema())
        validator = Draft202012Validator({'$ref': '#/$defs/ref', '$defs': schema['$defs']})
        self.assertTrue(validator.is_valid(dict(layer='syntax', id='unit', snapshotId='s1', profileId='p1')))
        self.assertFalse(validator.is_valid(dict(layer='syntax', id='unit', snapshotId='s1')))
        self.assertFalse(validator.is_valid(dict(layer='intent', id='unit', snapshotId='s1', profileId='p1')))

import copy
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import semiconductor_ir as ir


def node(kind, **fields):
    return dict(id='n1', kind=kind, layer='syntax', snapshotId='s1', profileId='p1',
                origin=dict(adapter='parser', version='1', inputDigest='a' * 64,
                            sourceSpans=[dict(artifactId='A', start=0, end=1)]),
                quality='complete', diagnosticRefs=[], **fields)


class NodeSchemaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = json.loads((ROOT / 'contracts/schemas/semiconductor-ir-candidate.schema.json').read_text('utf8'))
        cls.validator = Draft202012Validator(schema)

    def test_reference_shapes_and_selection_are_checked(self):
        endpoint = node('Endpoint', instanceRef='i1', portOrSignalRef='p1', selection=dict(kind='whole'))
        self.assertTrue(self.validator.is_valid(endpoint))
        for changed in (dict(instanceRef=None), dict(portOrSignalRef=['p1']),
                        dict(selection=dict(kind='dynamic', certainty='conservative')),
                        dict(selection=dict(kind='whole', index=0))):
            bad = dict(endpoint, **changed)
            self.assertFalse(self.validator.is_valid(bad), changed)
            self.assertTrue(ir.validate_node(bad), changed)

    def test_type_width_and_dimensions_are_structural_requirements(self):
        t = node('Type', typeKind='Bits', widthState='unknown', width=None, widthReason='blackbox',
                 signedness='unknown', logicStates='unknown', unit=None, domain=None,
                 dimensions=dict(packed=[], unpacked=[]))
        self.assertTrue(self.validator.is_valid(t))
        for changed in (dict(width='0'), dict(widthReason=''), dict(dimensions=dict(packed=[], unpacked=[dict(count=0, direction='ascending')]))):
            bad = dict(t, **changed)
            self.assertFalse(self.validator.is_valid(bad), changed)
            self.assertTrue(ir.validate_node(bad), changed)

    def test_connection_overlap_uses_ranges_without_expanding_bits(self):
        segment = dict(sourceEndpointId='e1', targetEndpointId='e2', sourceLsbOffset=0,
                       targetLsbOffset=0, length=10**12, order='forward')
        conn = node('Connection', sourceEndpoints=['e1'], targetEndpoints=['e2'], bitMapping=[segment],
                    conversion=dict(kind='none', sourceWidth=None, targetWidth=None), sourceSpans=[])
        self.assertEqual(ir.validate_node(conn), [])
        overlap = copy.deepcopy(conn)
        overlap['bitMapping'].append(dict(segment, targetLsbOffset=10**12 - 1, length=1))
        self.assertTrue(any('already mapped' in message for _, message in ir.validate_node(overlap)))

    def test_plural_refs_and_invalid_kind_do_not_pass_or_crash(self):
        port = node('Port', ownerRef='u1', name='p', direction='input', typeRef='t1', domainRefs='d1')
        self.assertTrue(ir.validate_node(port))
        self.assertFalse(self.validator.is_valid(port))
        self.assertTrue(ir.validate_node(dict(port, kind=[])))

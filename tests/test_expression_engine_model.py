import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import expression_model as m

SPAN = dict(artifactId='spec', startByte=0, endByte=3)


def node(kind, children=(), **extra):
    return dict(id=extra.pop('id', 'n'), kind=kind, sourceSpan=SPAN, children=list(children),
                typeRef=None, resolution=None, provenance=None, **extra)


def ref(id='r'):
    return node('ref', id=id, ref=dict(symbolRef='sym.wr_ptr', domainRef='clk', phase='sampled', cycleOffset=0))


def lit(literal, id='l'):
    return node('literal', id=id, literal=literal)


def context(**over):
    base = dict(snapshotId='s1', profileId='p1', scopeRef='fifo', event='posedge clk', domainRef='clk',
                phase='sampled', cycleOffset=0, inputDigest='sha256:ab', limits=dict(maxDepth=128),
                bindings=[dict(symbolRef='a', at=dict(phase='sampled', cycleOffset=0), value=dict(type='Bool', value=True))])
    base.update(over)
    return base


class AstTests(unittest.TestCase):
    def test_every_kind_and_literal_type_is_accepted(self):
        literals = [dict(type='Bool', value=True), dict(type='Int', value='-123456789012345678901234567890'),
                    dict(type='UInt', value='255'), dict(type='Enum', enumRef='state_t', value='IDLE'),
                    dict(type='Quantity', value='5', unit='ns'),
                    dict(type='Bits', width=4, signed=False, logicStates=True, digits='10xz')]
        for literal in literals:
            self.assertEqual(m.node_problems(lit(literal)), [], literal)
        tree = node('binary', [node('unary', [ref('a')], id='u', operator='!'),
                               node('call', [lit(literals[2], 'b'), lit(literals[2], 'c')], id='f',
                                    function='min', functionSpecVersion='1')],
                    id='root', operator='&&')
        self.assertEqual(m.tree_problems(tree), [])

    def test_literal_boundaries_are_rejected(self):
        bad = [dict(type='Int', value=5), dict(type='Int', value='01'), dict(type='UInt', value='-1'),
               dict(type='Bool', value='true'), dict(type='Quantity', value='5'), dict(type='Enum', value='A'),
               dict(type='Float', value='1.0'),
               dict(type='Bits', width=0, signed=False, logicStates=False, digits=''),
               dict(type='Bits', width=4, signed=False, logicStates=True, digits='10x'),
               dict(type='Bits', width=4, signed=False, logicStates=True, digits='1012'),
               dict(type='Bits', width=2, signed=False, logicStates=False, digits='1x'),
               dict(type='Bits', width=2, signed=False, digits='10')]
        for literal in bad:
            self.assertTrue(m.node_problems(lit(literal)), literal)

    def test_operator_and_function_allow_lists(self):
        for op in m.UNARY_OPS:
            self.assertEqual(m.node_problems(node('unary', [ref()], operator=op)), [])
        for op in m.BINARY_OPS:
            self.assertEqual(m.node_problems(node('binary', [ref('a'), ref('b')], operator=op)), [])
        for op in ('&', '|', '^', '?:', '<<', '**'):
            self.assertTrue(m.node_problems(node('binary', [ref('a'), ref('b')], operator=op)), op)
        self.assertTrue(m.node_problems(node('unary', [ref()], operator='+')))
        self.assertTrue(m.node_problems(node('call', [ref()], function='system', functionSpecVersion='1')))
        self.assertTrue(m.node_problems(node('call', [ref()], function='min')))  # no spec version

    def test_structure_ref_and_arity_errors(self):
        self.assertTrue(m.node_problems(node('binary', [ref()], operator='+')))
        self.assertTrue(m.node_problems(node('mux')))
        broken = ref()
        broken['ref']['cycleOffset'] = -1
        self.assertTrue(m.node_problems(broken))
        broken = ref()
        broken['ref']['phase'] = 'later'
        self.assertTrue(m.node_problems(broken))
        broken = ref()
        del broken['ref']['domainRef']
        self.assertTrue(m.node_problems(broken))
        broken = ref()
        del broken['provenance']
        self.assertTrue(m.node_problems(broken))
        broken = ref()
        broken['sourceSpan'] = dict(artifactId='spec', startByte=5, endByte=1)
        self.assertTrue(m.node_problems(broken))
        self.assertTrue(m.tree_problems(node('binary', [ref('x'), ref('x')], operator='+')))  # duplicate ids

    def test_type_is_separate_from_value(self):
        tree = ref()
        tree['typeRef'] = 'type.Bits8'
        self.assertEqual(m.node_problems(tree), [])
        tree['value'] = dict(type='Bool', value=True)
        self.assertTrue(m.node_problems(tree))  # a node carries no evaluated value


class ContextResultTests(unittest.TestCase):
    def test_valid_context_and_unique_bindings(self):
        self.assertEqual(m.context_problems(context()), [])
        one = context()['bindings'][0]
        later = copy.deepcopy(one)
        later['at']['cycleOffset'] = 1
        other_phase = copy.deepcopy(one)
        other_phase['at']['phase'] = 'post_update'
        self.assertEqual(m.context_problems(context(bindings=[one, later, other_phase])), [])
        self.assertTrue(m.context_problems(context(bindings=[one, copy.deepcopy(one)])))

    def test_context_errors(self):
        for field in m.CONTEXT_FIELDS:
            broken = context()
            del broken[field]
            self.assertTrue(m.context_problems(broken), field)
        self.assertTrue(m.context_problems(context(phase='x')))
        self.assertTrue(m.context_problems(context(cycleOffset=-1)))
        self.assertTrue(m.context_problems(context(profileId='')))
        self.assertTrue(m.context_problems(context(extra=1)))
        self.assertTrue(m.context_problems(context(bindings=[dict(symbolRef='a')])))

    def test_snapshot_or_profile_difference_changes_context_identity(self):
        a, b = context(), context(snapshotId='s2')
        self.assertNotEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(m.context_problems(b), [])

    def test_result_statuses(self):
        digest = dict(diagnosticRefs=[], dependencyRefs=['sym.a'], inputDigest='sha256:ab')
        self.assertEqual(m.result_problems(dict(status='value', value=dict(type='Bool', value=False), **digest)), [])
        xz = dict(type='Bits', width=2, signed=False, logicStates=True, digits='x1')
        self.assertEqual(m.result_problems(dict(status='value', value=xz, **digest)), [])  # X/Z value is still a value
        for status in ('unknown', 'unsupported', 'error', 'limit'):
            self.assertEqual(m.result_problems(dict(status=status, **{**digest, 'diagnosticRefs': ['d1']})), [], status)
            self.assertTrue(m.result_problems(dict(status=status, **digest)), status)  # needs a diagnostic
            self.assertTrue(m.result_problems(dict(status=status, value=xz, **{**digest, 'diagnosticRefs': ['d']})))
        self.assertTrue(m.result_problems(dict(status='value', **digest)))
        self.assertTrue(m.result_problems(dict(status='pass', **digest)))
        self.assertTrue(m.result_problems(dict(status='value', value=dict(type='Bool', value=True),
                                                diagnosticRefs=[], dependencyRefs=[])))


class SchemaTests(unittest.TestCase):
    def test_schema_enums_match_the_module(self):
        schema = json.loads((ROOT / 'contracts' / 'schemas' / 'expression-engine-candidate.schema.json').read_text('utf8'))
        defs = schema['$defs']
        props = defs['exprNode']['properties']
        self.assertEqual(tuple(props['kind']['enum']), m.KINDS)
        self.assertEqual(set(props['operator']['enum']), set(m.UNARY_OPS) | set(m.BINARY_OPS))
        self.assertEqual(tuple(props['function']['enum']), m.FUNCTIONS)
        self.assertEqual(tuple(defs['phase']['enum']), m.PHASES)
        self.assertEqual(tuple(defs['literal']['properties']['type']['enum']), m.LITERAL_TYPES)
        self.assertEqual(tuple(defs['evalResult']['properties']['status']['enum']), m.STATUSES)
        self.assertEqual(tuple(defs['exprNode']['required']), m.NODE_FIELDS)
        self.assertEqual(tuple(defs['evalContext']['required']), m.CONTEXT_FIELDS)


if __name__ == '__main__':
    unittest.main()

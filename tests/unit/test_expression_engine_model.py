import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import expression_model as m
import model_loader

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
    def test_tree_limits_cycles_and_duplicate_ids(self):
        cyclic = node('unary', operator='!')
        cyclic['children'].append(cyclic)
        self.assertTrue(any('cyclic tree' in p for p in m.tree_problems(cyclic)))
        deep = ref('leaf')
        for index in range(m.MAX_TREE_DEPTH):
            deep = node('unary', [deep], id=str(index), operator='!')
        self.assertTrue(any('depth limit' in p for p in m.tree_problems(deep)))
        wide = node('call', [ref(str(i)) for i in range(m.MAX_TREE_NODES)],
                    function='min', functionSpecVersion='1')
        self.assertTrue(any('node limit' in p for p in m.tree_problems(wide)))
        self.assertIn("duplicate node id 'r'", m.tree_problems(node('binary', [ref(), ref()], operator='+')))
        malformed = ref()
        malformed['id'] = []
        self.assertTrue(m.tree_problems(malformed))

    def test_payload_must_match_node_kind(self):
        invalid = lit(dict(type='Bool', value=True))
        invalid['operator'] = 'and'
        self.assertTrue(any('operator is not valid for literal' in p for p in m.node_problems(invalid)))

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

    def test_decimal_literals_reject_trailing_newline_and_malformed_text(self):
        for literal in (dict(type='Int', value='5\n'), dict(type='UInt', value='5\n'),
                        dict(type='Quantity', value='5\n', unit='ns'), dict(type='Int', value='+5'),
                        dict(type='UInt', value=''), dict(type='Int', value=' 5')):
            self.assertTrue(m.node_problems(lit(literal)), literal)
        self.assertEqual(m.node_problems(lit(dict(type='UInt', value='0'))), [])

    def test_fields_of_another_kind_are_rejected(self):
        cases = [
            (lit(dict(type='Bool', value=True)), 'operator', '**'),
            (lit(dict(type='Bool', value=True)), 'function', 'min'),
            (ref(), 'literal', dict(type='Bool', value=True)),
            (node('unary', [ref()], operator='!'), 'functionSpecVersion', '1'),
            (node('binary', [ref('a'), ref('b')], operator='+'), 'ref',
             dict(symbolRef='x', domainRef='clk', phase='sampled', cycleOffset=0)),
            (node('call', [ref()], function='min', functionSpecVersion='1'), 'operator', '+'),
        ]
        for base, name, value in cases:
            broken = copy.deepcopy(base)
            broken[name] = value
            self.assertTrue(m.node_problems(broken), (base['kind'], name))

    def test_literal_operator_is_rejected_even_when_allowed_elsewhere(self):
        broken = lit(dict(type='UInt', value='2'))
        broken['operator'] = '**'
        self.assertTrue(any('operator is not valid for literal' in p for p in m.node_problems(broken)))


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

    def test_binding_value_must_be_a_typed_literal(self):
        self.assertEqual(m.context_problems(context()), [])
        bad_values = ['garbage', dict(type='Int', value='5\n'), dict(type='Bool', value='true'),
                      dict(type='Bits', width=2, signed=False, logicStates=False, digits='1x')]
        for value in bad_values:
            binding = dict(symbolRef='a', at=dict(phase='sampled', cycleOffset=0), value=value)
            self.assertTrue(m.context_problems(context(bindings=[binding])), value)

    def test_snapshot_or_profile_difference_changes_context_identity(self):
        a, b = context(), context(snapshotId='s2')
        self.assertNotEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(m.context_problems(b), [])
        self.assertNotEqual(m.context_identity(a), m.context_identity(b))
        self.assertNotEqual(m.context_identity(a), m.context_identity(context(profileId='p2')))
        self.assertEqual(m.context_identity(a), m.context_identity(context(inputDigest='sha256:cd')))

    def test_snapshot_or_profile_mismatch_is_rejected(self):
        self.assertEqual(m.context_mismatch_problems(context(), context()), [])
        self.assertTrue(m.context_mismatch_problems(context(), context(snapshotId='s2')))
        self.assertTrue(m.context_mismatch_problems(context(), context(profileId='p2')))
        self.assertTrue(m.context_mismatch_problems(context(), context(profileId='')))  # invalid side

    def test_function_spec_version_difference_is_rejected(self):
        call = node('call', [lit(dict(type='UInt', value='1'))], id='f', function='clog2', functionSpecVersion='1')
        self.assertEqual(m.function_version_problems(call, dict(clog2='1')), [])
        self.assertTrue(m.function_version_problems(call, dict(clog2='2')))
        self.assertTrue(m.function_version_problems(call, {}))  # no known version: not guessed
        nested = node('unary', [call], id='u', operator='!')
        self.assertTrue(m.function_version_problems(nested, dict(clog2='2')))

    def test_missing_evidence_is_unknown_not_a_value(self):
        tree = node('binary', [ref('a'), ref('b')], id='root', operator='&&')
        tree['children'][0]['ref']['symbolRef'] = 'a'
        tree['children'][1]['ref']['symbolRef'] = 'zz'
        result = m.result_if_evidence_missing(tree, context())
        self.assertEqual(result['status'], 'unknown')
        self.assertNotIn('value', result)
        self.assertEqual(m.result_problems(result), [])
        self.assertTrue(result['diagnosticRefs'])
        self.assertEqual(result['dependencyRefs'], ['zz'])  # 'a' is bound
        self.assertEqual(result['inputDigest'], 'sha256:ab')

    def test_time_point_is_part_of_the_evidence(self):
        tree = ref('a')
        tree['ref'].update(symbolRef='a', phase='sampled', cycleOffset=1)  # bound only at offset 0
        self.assertEqual(m.result_if_evidence_missing(tree, context())['status'], 'unknown')
        tree['ref']['cycleOffset'] = 0
        self.assertIsNone(m.result_if_evidence_missing(tree, context()))  # decided elsewhere
        tree['ref']['phase'] = 'pre_sample'
        self.assertEqual(m.result_if_evidence_missing(tree, context())['status'], 'unknown')

    def test_ref_from_another_domain_is_not_evidenced_by_a_binding(self):
        tree = ref('a')
        tree['ref'].update(symbolRef='a', domainRef='OTHER', phase='sampled', cycleOffset=0)
        result = m.result_if_evidence_missing(tree, context())
        self.assertEqual(result['status'], 'unknown')
        self.assertNotIn('value', result)
        self.assertTrue(any(d.startswith('DOMAIN_MISMATCH:') for d in result['diagnosticRefs']))
        tree['ref']['domainRef'] = 'clk'
        self.assertIsNone(m.result_if_evidence_missing(tree, context()))

    def test_invalid_input_is_not_turned_into_unknown(self):
        self.assertIsNone(m.result_if_evidence_missing(node('mux'), context()))
        self.assertIsNone(m.result_if_evidence_missing(ref(), context(phase='x')))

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

    def test_schema_constrains_each_literal_type_and_node_kind(self):
        schema = json.loads((ROOT / 'contracts' / 'schemas' / 'expression-engine-candidate.schema.json').read_text('utf8'))
        defs = schema['$defs']
        literal_rules = {rule['if']['properties']['type']['const']: rule for rule in defs['literal']['allOf']}
        self.assertEqual(set(literal_rules), set(m.LITERAL_TYPES))
        node_rules = {rule['if']['properties']['kind']['const'] for rule in defs['exprNode']['allOf']}
        self.assertEqual(node_rules, set(m.KINDS))

    def test_schema_decimal_pattern_rejects_trailing_newline(self):
        schema = json.loads((ROOT / 'contracts' / 'schemas' / 'expression-engine-candidate.schema.json').read_text('utf8'))
        rules = {rule['if']['properties']['type']['const']: rule for rule in schema['$defs']['literal']['allOf']}
        for kind in ('Int', 'UInt', 'Quantity'):
            pattern = rules[kind]['then']['properties']['value']['pattern']
            self.assertIsNotNone(re.fullmatch(pattern, '5'), kind)
            self.assertIsNone(re.fullmatch(pattern, '5\n'), kind)


class CandidateLoaderTests(unittest.TestCase):
    def test_well_formed_literal_node_passes_schema_loader(self):
        self.assertEqual(model_loader.check_expression_candidate('exprNode', lit(dict(type='UInt', value='5'))), [])

    def test_literal_node_with_trailing_newline_is_rejected_by_schema_loader(self):
        self.assertTrue(model_loader.check_expression_candidate('exprNode', lit(dict(type='UInt', value='5\n'))))

    def test_node_with_unknown_kind_is_rejected_by_schema_loader(self):
        invalid = lit(dict(type='Bool', value=True))
        invalid['kind'] = 'lambda'
        self.assertTrue(model_loader.check_expression_candidate('exprNode', invalid))

    def test_context_missing_required_field_is_rejected_by_schema_loader(self):
        invalid = context()
        del invalid['snapshotId']
        self.assertTrue(model_loader.check_expression_candidate('evalContext', invalid))


if __name__ == '__main__':
    unittest.main()

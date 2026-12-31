from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.typed_expression_evaluation import evaluate
from sael.core.expression_model import result_problems


def node(kind, ident, children=(), **fields):
    return dict(id=ident, kind=kind, sourceSpan=dict(artifactId='spec', startByte=0, endByte=1),
                children=list(children), typeRef=None, resolution=None, provenance=None, **fields)


def ref(ident, phase='sampled', offset=0, domain='clk'):
    return node('ref', ident, ref=dict(symbolRef='ptr', domainRef=domain, phase=phase, cycleOffset=offset))


def context():
    return dict(snapshotId='s1', profileId='p1', scopeRef='fifo', event='posedge', domainRef='clk',
                phase='sampled', cycleOffset=0, inputDigest='digest', limits={},
                bindings=[
                    dict(symbolRef='ptr', at=dict(phase='sampled', cycleOffset=0),
                         value=dict(type='Bits', width=4, signed=False, digits='10xz', logicStates=True)),
                    dict(symbolRef='ptr', at=dict(phase='pre_sample', cycleOffset=1),
                         value=dict(type='Bits', width=4, signed=False, digits='10xz', logicStates=True))])


def run(tree, ctx=None, **options):
    return evaluate(tree, ctx or context(), snapshot_id='s1', profile_id='p1', **options)


class TypedEvaluationTests(unittest.TestCase):
    def test_masked_unobserved_reference_keeps_source_diagnostic(self):
        false = node('literal', 'false', literal=dict(type='Bool', value=False))
        result = run(node('binary', 'and', [false, ref('missing', 'post_update', 0)], operator='&&'))
        self.assertEqual(result['value'], dict(type='Bool', value=False))
        self.assertEqual(result['dependencyRefs'], ['ptr'])
        self.assertIn('UNBOUND:ptr@post_update+0', result['diagnosticRefs'])

    def test_integer_growth_is_not_bits_overflow_or_unknown(self):
        a = node('literal', 'a', literal=dict(type='Int', value='255'))
        b = node('literal', 'b', literal=dict(type='Int', value='1'))
        self.assertEqual(run(node('binary', 'sum', [a, b], operator='+'))['value'],
                         dict(type='Int', value='256'))
        from sael.core.expression_engine import apply, MAX_INTEGER_BITS
        large = dict(type='Int', value=1 << (MAX_INTEGER_BITS - 1))
        result = apply('*', large, dict(type='Int', value=2))
        self.assertEqual((result['status'], result['code']), ('limit', 'INTEGER_LIMIT'))
        self.assertEqual(apply('+', dict(type='UInt', value=0), dict(type='UInt', value=1))['value'],
                         dict(type='UInt', value=1))

    def test_phase_and_offset_are_part_of_binding_identity(self):
        children = [ref('now'), ref('past', 'pre_sample', 1)]
        result = run(node('binary', 'eq', children, operator='==='))
        self.assertEqual(result['value'], dict(type='Bool', value=True))
        self.assertEqual(result['dependencyRefs'], ['ptr'])
        self.assertEqual(result_problems(result), [])
        ordinary = run(node('binary', 'eq', children, operator='=='))
        self.assertEqual(ordinary['status'], 'unknown')
        self.assertIn('FOUR_STATE', ordinary['diagnosticRefs'])
        absent = run(ref('missing', 'post_update', 0))
        self.assertEqual(absent['status'], 'unknown')
        self.assertTrue(absent['diagnosticRefs'][0].startswith('UNBOUND:'))
        self.assertNotIn('value', absent)

    def test_domain_and_version_never_substitute(self):
        self.assertEqual(run(ref('other', domain='other'))['diagnosticRefs'][0], 'DOMAIN_MISMATCH:ptr')
        self.assertEqual(evaluate(ref('r'), context(), snapshot_id='s2', profile_id='p1')['status'], 'error')
        call = node('call', 'f', [ref('r')], function='is_known', functionSpecVersion='v1')
        self.assertEqual(run(call)['status'], 'unsupported')
        self.assertEqual(run(call, function_versions={'is_known': 'v1'})['value'], dict(type='Bool', value=False))

    def test_declared_types_and_bits_arithmetic_are_not_inferred(self):
        r = ref('r')
        r['typeRef'] = 'bits4'
        self.assertEqual(run(r)['status'], 'unsupported')
        self.assertEqual(run(r, types={'bits4': ('Bits', 4, False)})['value']['digits'], '10xz')
        self.assertEqual(run(r, types={'bits4': ('Bits', 4, True)})['diagnosticRefs'], ['TYPE_REF_MISMATCH'])
        result = run(node('binary', 'sum', [ref('a'), ref('b')], operator='+'))
        self.assertEqual(result['status'], 'unsupported')
        self.assertEqual(result['diagnosticRefs'], ['BITS_ARITHMETIC'])

    def test_literal_arithmetic_and_cancellation(self):
        a = node('literal', 'a', literal=dict(type='Int', value='-7'))
        b = node('literal', 'b', literal=dict(type='Int', value='3'))
        result = run(node('binary', 'div', [a, b], operator='/'))
        self.assertEqual(result['value'], dict(type='Int', value='-2'))
        self.assertEqual(run(a, cancelled=lambda: True)['diagnosticRefs'], ['CANCELLED'])

    def test_cli_reads_explicit_context_and_returns_nonzero_for_unknown(self):
        from sael.cli.main import parse, execute
        with tempfile.TemporaryDirectory() as directory:
            expression = Path(directory) / 'expression.json'
            ctx = Path(directory) / 'context.json'
            expression.write_text(json.dumps(ref('r', 'post_update')), encoding='utf8')
            ctx.write_text(json.dumps(context()), encoding='utf8')
            args = parse(['eval-typed-expression', str(expression), str(ctx),
                          '--snapshot-id', 's1', '--profile-id', 'p1'])
            result, code = execute(args)
            self.assertEqual((result['status'], code), ('unknown', 3))
            expression.write_text(json.dumps(ref('r')), encoding='utf8')
            result, code = execute(args)
            self.assertEqual((result['value']['digits'], code), ('10xz', 0))


if __name__ == '__main__':
    unittest.main()

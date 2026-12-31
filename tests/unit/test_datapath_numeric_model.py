import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import datapath_numeric_model as m

SNAPSHOT = {'contentHash': 'b' * 64, 'span': {'startLine': 1, 'startColumn': 1, 'endLine': 2, 'endColumn': 1}}
ANCHOR = {'id': 'ANC-1', 'artifact': 'ART-1', 'anchorKind': 'md_block',
          'locator': {'type': 'md_block', 'fingerprint': 'a' * 64}, 'snapshot': SNAPSHOT}
COMMON = {'snapshotId': 'snap1', 'profileId': 'default', 'reviewState': m.UNKNOWN, 'anchor': ANCHOR}


def fmt(**kw):
    r = {'id': 'FMT-1', 'type': 'DataFormat', 'width': 8, 'signed': True, 'encoding': 'twos', 'fractionBits': 0,
         'scale': 1, 'zeroPoint': 0, 'laneCount': 1, 'laneOrder': 'lsb-first', 'packing': m.UNKNOWN,
         'floatFormat': m.UNKNOWN, 'specialValues': m.UNKNOWN, 'signedZero': m.UNKNOWN, 'ftz': m.UNKNOWN, **COMMON}
    r.update(kw)
    return r


def op(**kw):
    r = {'id': 'OP-1', 'type': 'NumericOperation', 'operandRefs': ['FMT-1'], 'resultRef': 'FMT-1',
         'mathDefinition': 'a*b', 'intermediateFormats': ['FMT-1'], 'rounding': m.UNKNOWN,
         'overflowPolicy': m.UNKNOWN, 'underflowPolicy': m.UNKNOWN, 'invalidValuePolicy': m.UNKNOWN,
         'exceptionPolicy': m.UNKNOWN, 'accumulatorWidth': m.UNKNOWN, 'referenceModelRef': m.UNKNOWN, **COMMON}
    r.update(kw)
    return r


def stage(**kw):
    r = {'id': 'ST-1', 'type': 'PipelineStage', 'operation': m.UNKNOWN, 'inputRefs': ['FMT-1'],
         'outputRefs': ['FMT-1'], 'acceptEvent': 'valid', 'produceEvent': 'done', 'outputAcceptEvent': m.UNKNOWN,
         'stallRule': m.UNKNOWN, 'flushRule': m.UNKNOWN, 'resetRule': m.UNKNOWN, 'bubbleRule': m.UNKNOWN,
         'transactionId': m.UNKNOWN, 'latency': 3, 'latencyKind': m.UNKNOWN, 'ii': 1, 'reductionOrder': m.UNKNOWN,
         'roundingPoint': m.UNKNOWN, 'maskRule': m.UNKNOWN, 'tailRule': m.UNKNOWN, **COMMON}
    r.update(kw)
    return r


def budget(**kw):
    r = {'id': 'EB-1', 'type': 'ErrorBudget', 'metric': 'abs', 'limit': 1, 'domain': 'all',
         'zeroReferencePolicy': m.UNKNOWN, **COMMON}
    r.update(kw)
    return r


def refvec(**kw):
    r = {'id': 'RV-1', 'type': 'ReferenceVector', 'modelVersion': '1.0', 'dependency': m.UNKNOWN,
         'precision': 'int64', 'seed': 7, 'inputDigest': m.UNKNOWN, **COMMON}
    r.update(kw)
    return r


class DatapathNumericTest(unittest.TestCase):
    def test_format_rejects_invalid_scalar_shapes(self):
        for changes in ({'scale': -1}, {'scale': float('inf')}, {'laneOrder': 3},
                        {'encoding': 4}, {'zeroPoint': 'zero'}):
            with self.subTest(changes=changes):
                self.assertTrue(m.validate_record(fmt(**changes)))
        self.assertEqual(m.validate_record(fmt(scale=0.5, zeroPoint=-2)), [])

    def test_references_cannot_cross_snapshot_or_profile(self):
        self.assertTrue(m.check_references([fmt(profileId='other'), op()]))
        self.assertTrue(m.check_references([fmt(snapshotId='snap2'), op()]))
        self.assertTrue(m.validate_record({'type': []}))
        self.assertTrue(m.validate_record(fmt(anchor={'anchorKind': []})))
        self.assertTrue(m.validate_record(fmt(scale=float('nan'))))

    def test_valid_records_with_optional_instance_anchor(self):
        for r in (fmt(instance='top.u0'), op(), stage(), budget(), refvec()):
            self.assertEqual(m.validate_record(r, 'snap1', 'default'), [])

    def test_unknown_is_accepted_and_reported_unresolved(self):
        self.assertEqual(m.unresolved_fields(op()), ['rounding', 'overflowPolicy', 'underflowPolicy',
                                                     'invalidValuePolicy', 'exceptionPolicy', 'accumulatorWidth',
                                                     'referenceModelRef'])
        self.assertEqual(m.validate_record(fmt(scale=m.UNKNOWN, width=m.UNKNOWN)), [])

    def test_numeric_and_pipeline_attributes_are_required(self):
        for kind, rec in (('DataFormat', fmt()), ('NumericOperation', op()), ('PipelineStage', stage())):
            for name in m.FIELDS[kind]:
                r = dict(rec)
                del r[name]
                self.assertTrue(m.validate_record(r, 'snap1', 'default'), (kind, name))

    def test_accumulator_width_and_operation_values(self):
        self.assertEqual(m.validate_record(op(accumulatorWidth=19)), [])
        self.assertTrue(m.validate_record(op(accumulatorWidth=0)))
        self.assertTrue(m.validate_record(op(accumulatorWidth=True)))
        self.assertEqual(m.validate_record(stage(operation='mul', latencyKind='fixed')), [])
        self.assertEqual(m.validate_record(fmt(specialValues='nan,inf', packing='2x8')), [])
        self.assertTrue(m.validate_record(fmt(specialValues=['nan', 'inf'])))

    def test_missing_field_is_error_not_default(self):
        r = fmt()
        del r['scale']
        self.assertTrue(any(e.startswith('scale') for e in m.validate_record(r)))

    def test_boundaries(self):
        self.assertTrue(m.validate_record(fmt(width=0)))
        self.assertEqual(m.validate_record(fmt(width=1, fractionBits=1)), [])
        self.assertTrue(m.validate_record(fmt(width=8, fractionBits=9)))
        self.assertTrue(m.validate_record(fmt(fractionBits=-1)))
        self.assertTrue(m.validate_record(fmt(laneCount=True)))
        self.assertTrue(m.validate_record(fmt(signed='yes')))
        self.assertEqual(m.validate_record(stage(latency=0, ii=0)), [])
        self.assertTrue(m.validate_record(stage(latency=-1)))
        self.assertTrue(m.validate_record(op(operandRefs=[])))

    def test_type_and_extra_fields(self):
        self.assertTrue(m.validate_record({'type': 'Other'}))
        self.assertTrue(m.validate_record(budget(extra=1)))
        self.assertTrue(m.validate_record(budget(limit='')))
        self.assertTrue(m.validate_record(budget(id='bad id')))
        self.assertTrue(m.validate_record(fmt(anchor={})))

    def test_anchor_follows_doc19_fields(self):
        good = dict(ANCHOR)
        self.assertEqual(m.validate_record(fmt(anchor=good)), [])
        for bad in ({**good, 'id': 'anc 1'}, {**good, 'artifact': 'art'}, {**good, 'anchorKind': 'file'},
                    {**good, 'locator': 'x'}, {**good, 'locator': {'fingerprint': 'A' * 64}},
                    {**good, 'locator': {'fingerprint': 'a' * 63}}, 'ANC-1', []):
            self.assertTrue(m.validate_record(fmt(anchor=bad)), bad)

    def test_anchor_snapshot_hash_and_span_are_required(self):
        for bad in ({k: v for k, v in ANCHOR.items() if k != 'snapshot'},
                    {**ANCHOR, 'snapshot': {'span': SNAPSHOT['span']}},
                    {**ANCHOR, 'snapshot': {'contentHash': 'B' * 64, 'span': SNAPSHOT['span']}},
                    {**ANCHOR, 'snapshot': {'contentHash': 'b' * 64}},
                    {**ANCHOR, 'snapshot': {**SNAPSHOT, 'span': {**SNAPSHOT['span'], 'endLine': 1, 'endColumn': 1}}},
                    {**ANCHOR, 'snapshot': {**SNAPSHOT, 'span': {**SNAPSHOT['span'], 'startLine': 0}}},
                    {**ANCHOR, 'snapshot': {**SNAPSHOT, 'span': {**SNAPSHOT['span'], 'extra': 1}}}):
            self.assertTrue(m.validate_record(fmt(anchor=bad)), bad)

    def test_snapshot_id_must_be_nonempty_string(self):
        for bad in ('', 1, None):
            self.assertTrue(m.validate_record(fmt(snapshotId=bad)))
        self.assertEqual(m.validate_record(fmt(snapshotId='a' * 64)), [])

    def test_snapshot_and_profile_mismatch(self):
        self.assertTrue(m.validate_record(fmt(), 'snap2', 'default'))
        self.assertTrue(m.validate_record(fmt(), 'snap1', 'other'))
        self.assertTrue(m.validate_record(fmt(profileId='bad profile')))

    def test_references(self):
        self.assertEqual(m.check_references([fmt(), op(), stage()]), [])
        errs = m.check_references([fmt(), op(resultRef='NOPE')])
        self.assertEqual(len(errs), 1)
        self.assertIn('NOPE', errs[0])

    def test_mixed_snapshot_profile_and_duplicate_ids_are_rejected(self):
        self.assertTrue(m.check_references([fmt(), op(snapshotId='snap2')]))
        self.assertTrue(m.check_references([fmt(), op(profileId='other', operandRefs=['FMT-1'])]))
        self.assertTrue(m.check_references([fmt(), fmt()]))
        self.assertTrue(m.check_references([fmt(), op(), op(id='OP-1', resultRef='FMT-1')]))

    def test_anchor_required_fields_are_enforced(self):
        self.assertTrue(m.validate_record(fmt(anchor={'foo': 1})))
        self.assertTrue(m.validate_record(fmt(anchor={**ANCHOR, 'anchorKind': m.UNKNOWN})))
        self.assertTrue(m.validate_record(fmt(anchor={k: v for k, v in ANCHOR.items() if k != 'locator'})))
        self.assertTrue(m.validate_record(fmt(anchor={**ANCHOR, 'locator': {'type': 'md_block'}})))
        missing = fmt()
        del missing['anchor']
        self.assertTrue(m.validate_record(missing))

    def test_reference_targets_must_have_the_stated_type(self):
        eb = budget(id='EB-2')
        self.assertTrue(m.check_references([fmt(), eb, op(operandRefs=['EB-2'])]))
        self.assertTrue(m.check_references([fmt(), eb, op(resultRef='EB-2')]))
        self.assertTrue(m.check_references([fmt(), eb, op(intermediateFormats=['EB-2'])]))
        self.assertTrue(m.check_references([fmt(), eb, stage(inputRefs=['EB-2'])]))
        self.assertTrue(m.check_references([fmt(), eb, op(referenceModelRef='EB-2')]))
        self.assertEqual(m.check_references([fmt(), refvec(), op(referenceModelRef='RV-1')]), [])

    def test_reference_model_ref_must_resolve(self):
        errs = m.check_references([fmt(), op(referenceModelRef='NOPE')])
        self.assertEqual(len(errs), 1)
        self.assertIn('NOPE', errs[0])

    def test_result_ref_must_be_a_reference_string(self):
        self.assertTrue(m.validate_record(op(resultRef=5)))
        self.assertTrue(m.validate_record(op(referenceModelRef='')))
        self.assertEqual(m.validate_record(op(resultRef='unknown')), [])

    def test_error_metric_is_limited_to_stated_kinds(self):
        for good in ('abs', 'rel', 'ulp', 'bit_exact', m.UNKNOWN):
            self.assertEqual(m.validate_record(budget(metric=good)), [])
        for bad in ('mean', 'ABS', '', ['abs']):
            self.assertTrue(m.validate_record(budget(metric=bad)), bad)

    def test_admit_rejects_invalid_records_of_pinned_scope_only(self):
        records = [fmt(), op(resultRef=5), fmt(snapshotId='other'), fmt(profileId='gate', anchor={})]
        kept, rejected = m.admit(records, 'snap1', 'default')
        self.assertEqual([r['id'] for r in rejected], ['OP-1'])
        self.assertEqual(len(kept), 3)

    def test_review_state_is_required_and_nonempty(self):
        r = fmt()
        del r['reviewState']
        self.assertTrue(m.validate_record(r))
        self.assertTrue(m.validate_record(fmt(reviewState='')))
        self.assertTrue(m.validate_record(fmt(reviewState=1)))
        self.assertEqual(m.validate_record(fmt(reviewState='candidate')), [])

    def test_reference_vector_fields_are_required(self):
        for name in m.FIELDS['ReferenceVector']:
            r = refvec()
            del r[name]
            self.assertTrue(m.validate_record(r), name)
        self.assertTrue(m.validate_record(refvec(seed=True)))
        self.assertTrue(m.validate_record(refvec(extra=1)))
        self.assertEqual(m.validate_record(refvec(dependency='numpy', inputDigest='c' * 64)), [])

    def test_records_without_version_scope_are_rejected_not_kept_as_current(self):
        no_snapshot = {k: v for k, v in fmt().items() if k != 'snapshotId'}
        no_profile = {k: v for k, v in fmt().items() if k != 'profileId'}
        kept, rejected = m.admit([no_snapshot, no_profile], 'snap1', 'default')
        self.assertEqual(kept, [])
        self.assertEqual([r['id'] for r in rejected], ['FMT-1', 'FMT-1'])

    def test_schema_matches_field_lists(self):
        schema = json.loads((ROOT / 'contracts/schemas/datapath-numeric-candidate.schema.json').read_text(encoding='utf-8'))
        for kind, names in m.FIELDS.items():
            d = schema['$defs'][kind]
            self.assertEqual(set(d['required']), set(m.COMMON) | set(names) | {'anchor'})
            self.assertEqual(set(d['properties']), set(m.COMMON) | set(names) | {'instance', 'anchor'})


if __name__ == '__main__':
    unittest.main()

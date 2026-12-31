"""Code coverage candidate data contract (docs/58 9.1)."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from model_loader import load_code_coverage_candidate
from sael.verification.code_coverage import import_document, regions_for_source_line, summarize

D = 'sha256:' + 'a' * 64


def excl(**over):
    doc = dict(id='E1', snapshotId='S1', profileId='P1', origin='tool', approval='approved', artifactDigest=D,
               anchor=dict(artifactRef='rtl/fifo.sv', startLine=10, endLine=10))
    doc.update(over)
    return doc


def base():
    def region(rid, kind, **extra):
        return dict(id=rid, metricKind=kind, instanceRef='tb.dut', artifactRef='rtl/fifo.sv',
                    sourceSpans=[dict(startLine=10, endLine=12)], toolRegionKey='k-' + rid, **extra)
    return dict(
        version='candidate-0.1',
        snapshotId='S1',
        profileId='P1',
        report=dict(runId='run1', toolId='toolA', toolVersion='1.0', compileDigest=D,
                    instrumentationDigest=D, sourceDigest=D,
                    metricDefinitions=[dict(metricKind='line', toolDefinition={}),
                                       dict(metricKind='branch', toolDefinition={'condition': 'toolA-native'})],
                    regionRefs=['L1', 'B1']),
        regions=[region('L1', 'line'), region('B1', 'branch', branchOutcome='true')],
        measurements=[dict(regionRef='L1', hitCount=5, status='measured'),
                      dict(regionRef='B1', status='unmeasured')])


class CodeCoverageModel(unittest.TestCase):
    def test_candidate_import_resolves_only_verified_source(self):
        doc = base()
        run = import_document(doc, {'rtl/fifo.sv': 20}, source_digest=D)
        self.assertEqual(summarize(run['regions'])['line']['covered'], 1)
        self.assertEqual(len(regions_for_source_line(run, 'rtl/fifo.sv', 11)), 2)
        stale = import_document(doc, {'rtl/fifo.sv': 20}, source_digest='sha256:' + 'b' * 64)
        self.assertEqual(summarize(stale['regions'])['line']['unknown'], 1)
        self.assertEqual(regions_for_source_line(stale, 'rtl/fifo.sv', 11), [])

    def load(self, doc):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'cov.json'
            path.write_text(json.dumps(doc), encoding='utf8')
            return load_code_coverage_candidate(path)

    def bad(self, mutate, text=None):
        doc = base()
        mutate(doc)
        with self.assertRaises(ValueError) as cm:
            self.load(doc)
        if text:
            self.assertIn(text, str(cm.exception))

    def test_valid_preserves_tool_definition_and_unmeasured_vs_zero(self):
        doc = base()
        doc['measurements'].append(dict(regionRef='B1', status='measured', hitCount=0))
        doc['measurements'].pop(1)
        loaded = self.load(doc)
        self.assertEqual(loaded['report']['metricDefinitions'][1]['toolDefinition'], {'condition': 'toolA-native'})
        self.assertEqual(loaded['measurements'][1]['hitCount'], 0)
        self.assertEqual(self.load(base())['measurements'][1].get('hitCount'), None)

    def test_missing_report_field(self):
        self.bad(lambda d: d['report'].pop('compileDigest'))

    def test_bad_digest_and_unknown_metric(self):
        self.bad(lambda d: d['report'].update(sourceDigest='abc'))
        self.bad(lambda d: d['regions'][0].update(metricKind='path'))

    def test_candidate_version_and_tool_version_checked(self):
        self.bad(lambda d: d.update(version='candidate-0.2'))
        self.bad(lambda d: d['report'].update(toolVersion=''))
        self.bad(lambda d: d['report'].pop('toolVersion'))

    def test_profile_and_snapshot_fields_not_in_candidate_schema(self):
        self.bad(lambda d: d['report'].update(profileId='p1'))
        self.bad(lambda d: d['report'].update(snapshotId='s1'))

    def test_unknown_field_rejected(self):
        self.bad(lambda d: d['report'].update(percent=100))

    def test_unmeasured_must_not_carry_hit_count(self):
        self.bad(lambda d: d['measurements'][1].update(hitCount=0), 'hitCount')

    def test_measured_requires_hit_count(self):
        self.bad(lambda d: d['measurements'][0].pop('hitCount'), 'hitCount')

    def test_exclusion_ref_consistency(self):
        self.bad(lambda d: d['measurements'][1].update(status='excluded'), 'exclusionRef')
        self.bad(lambda d: d['measurements'][1].update(exclusionRef='x'), 'exclusionRef')

    def test_dangling_and_duplicate_references(self):
        self.bad(lambda d: d['measurements'][0].update(regionRef='nope'), 'unknown region')
        self.bad(lambda d: d['measurements'].append(copy.deepcopy(d['measurements'][0])), 'duplicate measurement')
        self.bad(lambda d: d['regions'].append(copy.deepcopy(d['regions'][0])), 'duplicate region')
        self.bad(lambda d: d['report']['regionRefs'].pop(), 'regionRefs')

    def test_metric_without_definition(self):
        self.bad(lambda d: d['report'].update(metricDefinitions=[dict(metricKind='line', toolDefinition={})]),
                 'no metricDefinition')

    def test_outcome_fields_only_on_matching_metric(self):
        self.bad(lambda d: d['regions'][0].update(toggleDirection='rise'), 'only valid for toggle')

    def test_inverted_span_rejected_empty_span_kept_unresolved(self):
        self.bad(lambda d: d['regions'][0].update(sourceSpans=[dict(startLine=5, endLine=4)]), 'inverted')
        doc = base()
        doc['regions'][0]['sourceSpans'] = []
        self.assertEqual(self.load(doc)['regions'][0]['sourceSpans'], [])

    def test_document_pins_snapshot_and_profile(self):
        self.bad(lambda d: d.pop('snapshotId'))
        self.bad(lambda d: d.pop('profileId'))

    def test_exclusion_loaded_and_referenced(self):
        doc = base()
        doc['exclusions'] = [excl()]
        doc['measurements'][1] = dict(regionRef='B1', status='excluded', exclusionRef='E1')
        loaded = self.load(doc)
        self.assertEqual(loaded['exclusions'][0]['approval'], 'approved')
        self.assertEqual(loaded['exclusions'][0]['anchor'], dict(artifactRef='rtl/fifo.sv', startLine=10, endLine=10))

    def test_exclusion_profile_or_snapshot_differs_from_document(self):
        self.bad(lambda d: d.update(exclusions=[excl(profileId='P2')]), 'snapshot/profile differs')
        self.bad(lambda d: d.update(exclusions=[excl(snapshotId='S2')]), 'snapshot/profile differs')

    def test_exclusion_ref_must_exist(self):
        self.bad(lambda d: d['measurements'].__setitem__(1, dict(regionRef='B1', status='excluded', exclusionRef='nope')),
                 'not in exclusions')

    def test_ai_candidate_exclusion_stays_pending(self):
        doc = base()
        doc['exclusions'] = [excl(origin='ai_candidate', approval='pending')]
        self.assertEqual(self.load(doc)['exclusions'][0]['origin'], 'ai_candidate')
        self.bad(lambda d: d.update(exclusions=[excl(origin='ai_candidate', approval='approved')]),
                 'ai_candidate must stay pending')

    def test_unsupported_tool_attributes_kept_verbatim(self):
        doc = base()
        doc['regions'][0]['toolAttributes'] = {'vendorFlag': [1, 'raw']}
        self.assertEqual(self.load(doc)['regions'][0]['toolAttributes'], {'vendorFlag': [1, 'raw']})


if __name__ == '__main__':
    unittest.main()

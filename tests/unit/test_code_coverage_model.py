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

D = 'sha256:' + 'a' * 64


def base():
    def region(rid, kind, **extra):
        return dict(id=rid, metricKind=kind, instanceRef='tb.dut', artifactRef='rtl/fifo.sv',
                    sourceSpans=[dict(startLine=10, endLine=12)], toolRegionKey='k-' + rid, **extra)
    return dict(
        version='candidate-0.1',
        report=dict(runId='run1', toolId='toolA', toolVersion='1.0', compileDigest=D,
                    instrumentationDigest=D, sourceDigest=D,
                    metricDefinitions=[dict(metricKind='line', toolDefinition={}),
                                       dict(metricKind='branch', toolDefinition={'condition': 'toolA-native'})],
                    regionRefs=['L1', 'B1']),
        regions=[region('L1', 'line'), region('B1', 'branch', branchOutcome='true')],
        measurements=[dict(regionRef='L1', hitCount=5, status='measured'),
                      dict(regionRef='B1', status='unmeasured')])


class CodeCoverageModel(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()

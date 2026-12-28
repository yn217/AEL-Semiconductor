import unittest

from sael.analysis.rtl_intent_extraction import _extract_text, extract, select_input, validate_evidence
from sael.analysis.rtl_intent_comparison import compare_candidate


CASE = """module m #(parameter S=1)(output reg q);
always_comb case (S)
  default: q = 0;
  1: q = 1;
  2: q = 2;
endcase
endmodule"""


class RtlIntentBoundaries(unittest.TestCase):
    def test_input_selection_accepts_lazy_targets(self):
        syntax = dict(snapshotId='S', profileId='P', parseLevel='L1')
        elaborated = dict(syntax, parseLevel='elaborated')
        self.assertEqual(select_input(iter([syntax, elaborated])), [elaborated])
        self.assertEqual(select_input(iter([syntax])), [syntax])

    def test_default_before_explicit_items_does_not_mask_them(self):
        result = _extract_text(CASE, snapshot_id='S', profile_id='P')
        candidates = {c['assignedValue']: c for c in result['candidates']}
        self.assertEqual(candidates['0']['composedGuard']['evaluation'], 'false')
        self.assertEqual(candidates['1']['composedGuard']['evaluation'], 'true')
        self.assertEqual(candidates['2']['composedGuard']['evaluation'], 'false')
        self.assertEqual([e['order'] for e in candidates['0']['guardRefs']], [1, 2, 0])
        self.assertEqual(result['candidates'], _extract_text(CASE, snapshot_id='S', profile_id='P')['candidates'])
        for candidate in candidates.values():
            for span in candidate['sourceSpans']:
                if span['role'] == 'guard_selector':
                    self.assertEqual(CASE.encode()[span['startByte']:span['endByte']], b'S')

    def test_evidence_requires_matching_profile_and_guard_spans(self):
        sources = {'m.sv': CASE}
        candidate = extract(sources, snapshot_id='S', profile_id='P')['candidates'][0]
        self.assertTrue(validate_evidence(candidate, sources, 'S', profile_id='P')['accepted'])
        self.assertFalse(validate_evidence(candidate, sources, 'S', profile_id='Q')['accepted'])
        bad = dict(candidate, sourceSpans=[s for s in candidate['sourceSpans'] if s['role'] != 'guard'])
        self.assertFalse(validate_evidence(bad, sources, 'S', profile_id='P')['accepted'])

    def test_comparison_cannot_cross_instance_or_profile(self):
        candidate = dict(writeRefs=['q'], effectRefs=[], assignedValue='1', instanceRef='top.a',
                         snapshotId='S', profileId='P', composedGuard=dict(text='1'))
        expectation = dict(id='R', evidenceRef='review#R', signal='q', instanceRef='top.b',
                           kind='assignment_value', expression='0', booleanSignals=[])
        spec = dict(approved=True, evidenceRef='review', snapshotId='S', profileId='P',
                    searchComplete=True, expectations=[expectation])
        self.assertEqual(compare_candidate(candidate, spec, 'S', 'P')['result'], 'no_spec_found')
        self.assertEqual(compare_candidate(dict(candidate, instanceRef='top.b'), spec, 'S', 'P')['result'],
                         'diff_candidate')
        self.assertEqual(compare_candidate(dict(candidate, instanceRef=''), spec, 'S', 'P')['result'], 'unknown')
        self.assertEqual(compare_candidate(candidate, spec, 'S', 'Q')['result'], 'unknown')
        rejected = dict(spec, expectations=[dict(expectation, instanceRef='top.a', approved=False)])
        self.assertEqual(compare_candidate(candidate, rejected, 'S', 'P')['result'], 'unknown')

    def test_elaborated_instances_keep_widths_and_parameter_guards_separate(self):
        rtl = """module leaf #(parameter W=1)(input [W-1:0] d, output reg [W-1:0] q);
          always_comb if (W > 4) q = d; else q = 0;
        endmodule
        module top(input [3:0] a, input [7:0] b, output [3:0] x, output [7:0] y);
          leaf #(.W(4)) u4(.d(a), .q(x));
          leaf #(.W(8)) u8(.d(b), .q(y));
        endmodule"""
        result = extract({'top.sv': rtl}, snapshot_id='S', profile_id='P')
        targets = {t['instanceRef']: t['extractionTarget'] for t in result['targets'] if t['module'] == 'leaf'}
        for instance, width in [('top.u4', 4), ('top.u8', 8)]:
            target = targets[instance]
            self.assertEqual(target['parseLevel'], 'elaborated')
            self.assertEqual(next(s['width'] for s in target['symbolRefs'] if s['name'] == 'q'), width)
        assignments = {c['instanceRef']: c for c in result['candidates'] if c.get('module') == 'leaf'
                       and c.get('assignedValue') == 'd'}
        self.assertEqual(assignments['top.u4']['composedGuard']['evaluation'], 'false')
        self.assertEqual(assignments['top.u8']['composedGuard']['evaluation'], 'true')
        self.assertNotEqual(assignments['top.u4']['behaviorCandidate']['id'],
                            assignments['top.u8']['behaviorCandidate']['id'])

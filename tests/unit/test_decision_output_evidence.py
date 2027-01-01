from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.combination.canonical_combination_read import table


class DecisionOutputEvidenceTest(unittest.TestCase):
    def test_rtl_and_missing_sources_do_not_become_specification(self):
        outputs = [dict(id=k) for k in ('RTL', 'MISSING', 'SPEC')]
        rule = dict(id='R', selector={}, sourceAnchorRefs=['C'], priorityAnchorRefs=[], expectations={
            key: dict(kind='literal', value=dict(type='bool', value=True), sourceAnchorRefs=[anchor])
            for key, anchor in [('RTL', 'A'), ('MISSING', 'B'), ('SPEC', 'C')]})
        record = dict(id='DT', profileId='p', lifecycle='draft', rules=[rule], outputs=outputs,
                      axes=[dict(id='X', partitions=[dict(id='P')])])
        model = SimpleNamespace(profile='p', resolved={'A', 'C'}, reviews={}, by_kind={'DecisionTable': [record]},
            records={'A': dict(kind='Anchor', artifact='RTLFILE'), 'RTLFILE': dict(artifactKind='rtl'),
                     'C': dict(kind='Anchor', artifact='SPECFILE'), 'SPECFILE': dict(artifactKind='spec')})
        _, preview, _ = table(model, 'DT')
        cells = preview.page(0, 1)['rows'][0]['cells']
        self.assertEqual([c['specificationState'] for c in cells], ['unknown', 'unknown', 'needs_review'])
        self.assertEqual(cells[0]['candidateBasis'][0]['sourceBasis']['rtl'], ['A'])
        self.assertEqual(cells[0]['candidateBasis'][0]['sourceBasis']['ruleSpecification'], ['C'])
        self.assertEqual(cells[1]['candidateBasis'][0]['sourceBasis']['unresolved'], ['B'])

    def test_typed_values_and_checkpoint_evidence_are_scoped_to_output(self):
        values = [dict(kind='literal', value=dict(type='integer', value='0'), sourceAnchorRefs=['A']),
                  dict(kind='literal', value=dict(type='bool', value=False), sourceAnchorRefs=['B']),
                  dict(kind='hold', sourceAnchorRefs=['C']),
                  dict(kind='dont_care', sourceAnchorRefs=['D']),
                  dict(kind='literal', value=dict(type='bits', value='xz'), sourceAnchorRefs=['E']),
                  dict(kind='unknown', reason='pending', sourceAnchorRefs=[])]
        outputs = [dict(id='Y' + str(i)) for i in range(len(values))]
        rule = dict(id='R', selector={}, sourceAnchorRefs=['A'], priorityAnchorRefs=[],
                    expectations={o['id']: v for o, v in zip(outputs, values)})
        record = dict(id='DT', profileId='p', lifecycle='approved', rules=[rule], outputs=outputs,
                      axes=[dict(id='X', partitions=[dict(id='P')])])
        req = lambda id, anchor: dict(id=id, kind='Requirement', lifecycle='approved',
                                     applicability=dict(profiles=['p']), sourceAnchors=[anchor])
        trace = lambda id, req, pat: dict(id=id, relation='verified_by', scope=['p'], lifecycle='approved',
                                          **{'from': dict(id=req), 'to': dict(id=pat)})
        model = SimpleNamespace(profile='p', resolved=set('ABCDE'), valid_traces={'T1', 'T2'},
            reviews={k: dict(decision='approved') for k in ('DT', 'T1', 'T2')}, runs={'RUN': 'current'},
            records={**{k: dict(kind='Anchor', artifact='DOC') for k in 'ABCDE'},
                     'DOC': dict(artifactKind='spec')}, by_kind={
                'DecisionTable': [record], 'Requirement': [req('REQ1', 'A'), req('REQ2', 'B')],
                'VerificationObligation': [dict(id='O1', requirementId='REQ1', profileId='p', applicability='applicable'),
                                           dict(id='O2', requirementId='REQ2', profileId='p', applicability='applicable')],
                'VerificationPattern': [dict(id='P1', kind='VerificationPattern', profiles=['p'], requirements=['REQ1'], expected=[dict(id='C1', obligationRefs=['O1'])]),
                                        dict(id='P2', kind='VerificationPattern', profiles=['p'], requirements=['REQ2'], expected=[dict(id='C2', obligationRefs=['O2'])])],
                'Trace': [trace('T1', 'REQ1', 'P1'), trace('T2', 'REQ2', 'P2')],
                'EvidenceRun': [dict(id='RUN', profileId='p', provenance='real', results=[
                    dict(patternId='P1', checkpointId='C1', status='fail'),
                    dict(patternId='P2', checkpointId='OTHER', status='pass')])]})
        _, preview, _ = table(model, 'DT')
        cells = preview.page(0, 1)['rows'][0]['cells']
        self.assertEqual([c['expectationCandidates'][0] for c in cells], values)
        self.assertEqual([c['evidenceRefs'] for c in cells], [['RUN'], [], [], [], [], []])
        self.assertEqual([c['obligationRefs'] for c in cells], [['O1'], ['O2'], [], [], [], []])
        self.assertEqual([c['verificationState'] for c in cells[:2]], ['evidence_recorded', 'not_run'])

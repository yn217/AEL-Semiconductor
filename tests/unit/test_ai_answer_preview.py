import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
from ai_answer_preview import check_citations, preview_answer, question_bundle


class AnswerPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / 'examples/sync_fifo')
        trace = cls.model.records['TR-RTL-001']
        cls.req = trace['from']['id']
        cls.anchor = trace['anchors'][0]['anchorId']
        span = cls.model.anchor_spans[cls.anchor]
        source = cls.model.sources[cls.model.records[cls.anchor]['artifact']]
        quote = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        cls.answer = dict(snapshotId=cls.model.snapshot_id, profileId=cls.model.profile,
            requirementId=cls.req, targetRefs=[trace['id']], modelLabel='manual', verdict='insufficient',
            summary='Review the condition', limitations=['No simulation'], findings=[dict(anchorId=cls.anchor,
                quote=quote, category='condition', severity='medium', issue='Check condition', impact='Unknown')])

    def test_valid_source_is_bound_without_approval(self):
        result = preview_answer(self.model, self.answer)
        self.assertEqual(result['status'], 'candidate_review')
        self.assertEqual(result['findings'][0]['span'], self.model.anchor_spans[self.anchor])
        self.assertIn('自己申告', result['modelId'])

    def test_counterevidence_is_bound_and_rejected_when_quote_changes(self):
        citation = {k: self.answer['findings'][0][k] for k in ('anchorId', 'quote')}
        answer = dict(self.answer, counterevidence=[citation])
        result = preview_answer(self.model, answer)
        self.assertEqual(result['counterevidence'][0]['quoteCheck'], 'exact_match')
        self.assertEqual(check_citations(self.model, answer)['counterevidence'][0]['semanticSupport'], 'not_evaluated')
        answer['counterevidence'][0] = dict(citation, quote='invented')
        with self.assertRaises(ValueError):
            preview_answer(self.model, answer)
        self.assertEqual(check_citations(self.model, answer)['counterevidence'][0]['status'], 'quote_mismatch')

    def test_source_scope_is_independent_of_answer_content(self):
        first = preview_answer(self.model, self.answer)
        second = preview_answer(self.model, dict(self.answer, modelLabel='other', summary='Different answer'))
        self.assertEqual(first['inputDigest'], second['inputDigest'])
        self.assertNotEqual(first['answerDigest'], second['answerDigest'])
        self.assertEqual(first['sourceScopeDigest'], second['sourceScopeDigest'])
        self.assertTrue(first['targetScopeOnly'])

    def test_question_bundle_digest_is_separate_from_answer_and_bound_to_question(self):
        request = {k: self.answer[k] for k in ('snapshotId', 'profileId', 'requirementId', 'targetRefs')}
        request['question'] = 'Check the condition'
        first = preview_answer(self.model, self.answer, question_request=request)
        second = preview_answer(self.model, dict(self.answer, summary='Other answer'), question_request=request)
        changed = preview_answer(self.model, self.answer, question_request=dict(request, question='Other question'))
        self.assertEqual(first['inputBundleDigest'], second['inputBundleDigest'])
        self.assertNotEqual(first['inputBundleDigest'], changed['inputBundleDigest'])
        self.assertFalse(first['truthAssured'])
        self.assertEqual(first['semanticSupport'], 'not_evaluated')

    def test_question_exports_only_registered_scope(self):
        request = {k: self.answer[k] for k in ('snapshotId', 'profileId', 'requirementId', 'targetRefs')}
        request['question'] = 'Check the condition'
        bundle = question_bundle(self.model, request)
        self.assertIn(self.anchor, [c['anchorId'] for c in bundle['citations']])
        self.assertEqual(next(c['quote'] for c in bundle['citations'] if c['anchorId'] == self.anchor),
                         self.answer['findings'][0]['quote'])
        with self.assertRaises(ValueError):
            question_bundle(self.model, dict(request, targetRefs=['TR-UNKNOWN']))

    def test_question_includes_explicit_verification_pattern(self):
        trace = self.model.records['TR-VP-001-01-001']
        request = dict(snapshotId=self.model.snapshot_id, profileId=self.model.profile,
                       requirementId=trace['from']['id'], targetRefs=[trace['id']], question='Review pattern')
        bundle = question_bundle(self.model, request)
        self.assertEqual(bundle['verificationPatterns'][0]['pattern']['id'], trace['to']['id'])
        self.assertEqual(bundle['verificationPatterns'][0]['traceId'], trace['id'])
        with self.assertRaises(ValueError):
            question_bundle(self.model, dict(request, targetRefs=[trace['id'], trace['id']]))
        answer = dict(self.answer, requirementId=trace['from']['id'], targetRefs=[trace['id']], findings=[])
        self.assertEqual(preview_answer(self.model, answer)['status'], 'candidate_review')

    def test_question_reports_unresolved_anchors_and_bounds_references(self):
        model = copy.copy(self.model)
        model.resolved = self.model.resolved - {self.anchor}
        request = {key: self.answer[key] for key in ('snapshotId', 'profileId', 'requirementId', 'targetRefs')}
        request['question'] = 'Check missing evidence'
        bundle = question_bundle(model, request)
        self.assertIn(dict(anchorId=self.anchor, reason='unresolved'), bundle['unavailableAnchors'])
        self.assertNotIn(self.anchor, [item['anchorId'] for item in bundle['citations']])
        from ai_answer_preview import selected_targets
        oversized = dict(id=self.req, sourceAnchors=[f'ANC-{i}' for i in range(41)])
        with self.assertRaisesRegex(ValueError, 'Too many source anchors'):
            selected_targets(model, oversized, [])
        repeated = dict(id=self.req, sourceAnchors=['ANC-ONE'] * 4097)
        with self.assertRaisesRegex(ValueError, 'Too many anchor references'):
            selected_targets(model, repeated, [])

    def test_support_trace_requires_its_selected_pattern(self):
        parent = self.model.records['TR-VP-001-01-001']
        child = self.model.records['TR-CP-001-01-CP-02']
        anchor = child['anchors'][0]['anchorId']
        request = dict(snapshotId=self.model.snapshot_id, profileId=self.model.profile,
                       requirementId=parent['from']['id'], targetRefs=[child['id'], parent['id']], question='Check SVA')
        bundle = question_bundle(self.model, request)
        self.assertIn(anchor, [item['anchorId'] for item in bundle['citations']])
        with self.assertRaises(ValueError):
            question_bundle(self.model, dict(request, targetRefs=[child['id']]))
        citation = next(item for item in bundle['citations'] if item['anchorId'] == anchor)
        answer = dict(self.answer, requirementId=parent['from']['id'], targetRefs=request['targetRefs'],
                      findings=[dict(self.answer['findings'][0], anchorId=anchor, quote=citation['quote'])])
        self.assertEqual(preview_answer(self.model, answer)['findings'][0]['anchorId'], anchor)
        with self.assertRaises(ValueError):
            preview_answer(self.model, dict(answer, targetRefs=[child['id']]))

    def test_rejects_stale_forged_and_out_of_scope(self):
        for change in ('snapshot', 'profile', 'quote', 'trace', 'anchor'):
            answer = copy.deepcopy(self.answer)
            if change == 'snapshot': answer['snapshotId'] = 'old'
            if change == 'profile': answer['profileId'] = 'other'
            if change == 'quote': answer['findings'][0]['quote'] = 'forged'
            if change == 'trace': answer['targetRefs'] = ['TR-UNKNOWN']
            if change == 'anchor': answer['findings'][0]['anchorId'] = 'ANC-UNKNOWN'
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview_answer(self.model, answer)

    def test_citation_check_exact_match_is_not_approval(self):
        r = check_citations(self.model, self.answer)
        self.assertEqual(r['citations'][0]['status'], 'exact_match')
        artifact = self.model.records[self.model.records[self.anchor]['artifact']]
        self.assertEqual(r['citations'][0]['artifactId'], artifact['id'])
        self.assertEqual(r['citations'][0]['contentHash'], artifact['contentHash'])
        self.assertTrue(r['allExact'])
        self.assertFalse(r['approved'])
        self.assertFalse(r['truthAssured'])

    def test_citation_check_classifies_abnormal_cases(self):
        def run(change):
            answer = copy.deepcopy(self.answer)
            change(answer)
            return check_citations(self.model, answer)['citations'][0]['status']
        self.assertEqual(run(lambda a: a['findings'][0].update(quote='forged')), 'quote_mismatch')
        self.assertEqual(run(lambda a: a.update(snapshotId='old')), 'stale_version')
        self.assertEqual(run(lambda a: a.update(profileId='other')), 'stale_version')
        self.assertEqual(run(lambda a: a['findings'][0].update(anchorId='ANC-UNKNOWN')), 'invalid_reference')
        self.assertEqual(run(lambda a: a.update(targetRefs=[])), 'out_of_scope')
        self.assertEqual(run(lambda a: a.update(targetRefs=['TR-UNKNOWN'])), 'out_of_scope')
        self.assertEqual(run(lambda a: a['findings'].__setitem__(0, 'x')), 'malformed')

    def test_citation_check_empty_and_unresolved(self):
        self.assertFalse(check_citations(self.model, dict(self.answer, findings=[]))['allExact'])
        model = copy.copy(self.model)
        model.resolved = self.model.resolved - {self.anchor}
        self.assertEqual(check_citations(model, self.answer)['citations'][0]['status'], 'invalid_reference')
        with self.assertRaises(ValueError):
            check_citations(self.model, {})

    def test_citation_rejects_changed_artifact_digest(self):
        model = copy.copy(self.model)
        model.records = dict(self.model.records)
        artifact_id = model.records[self.anchor]['artifact']
        model.records[artifact_id] = dict(model.records[artifact_id], contentHash='0' * 64)
        result = check_citations(model, self.answer)
        self.assertEqual(result['citations'][0]['status'], 'source_digest_mismatch')
        self.assertFalse(result['allExact'])
        with self.assertRaisesRegex(ValueError, 'source_digest_mismatch'):
            preview_answer(model, self.answer)

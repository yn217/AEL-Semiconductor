import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from output_completeness import (CHECKER_VERSION, KEY_FIELDS, TRUNCATING_REASONS, check_output, finish_from_model_result,
                                 key_id, plan_requeue_set, requeue_policy, resolve_diagnostic, safe_check_output)
from output_completeness_store import OutputStore, StoreError
from run_ledger import RunLedger

S = {'taskId': 'T', 'attemptId': 'A'}
NORMAL = {'finishReason': 'stop'}


def exp(n, p='PER-1', v='v1', pas='P1'):
    return {'sourceOccurrenceId': 'OCC-%d' % n, 'perspectiveId': p, 'version': v, 'passId': pas}


def rec(n, **kw):
    r = dict(exp(n), **S, result='REQUIREMENTS', requirements=['r'], evidence=['loc'])
    r.update(kw)
    return r


def raw(*recs):
    return '\n'.join(json.dumps(r) for r in recs) + '\n'


class OutputCompletenessTest(unittest.TestCase):
    def test_provider_finish_variants_never_hide_truncation(self):
        for reason in ('MAX_TOKENS', 'max-output-tokens', ' LENGTH '):
            result = check_output(self.manifest(1), raw(rec(0)), {'finishReason': reason})
            self.assertEqual(result['termination'], 'TRUNCATED')
            self.assertFalse(result['complete'])
        self.assertEqual(check_output(self.manifest(1), raw(rec(0)), {'finishReason': []})['termination'], 'UNKNOWN')

    def manifest(self, n):
        return dict(S, expected=[exp(i) for i in range(n)])

    def test_complete(self):
        r = check_output(self.manifest(3), raw(*[rec(i) for i in range(3)]), NORMAL)
        self.assertTrue(r['complete'])
        self.assertEqual(r['remainingKeys'], [])

    def test_malformed_semantic_fields_are_quarantined(self):
        result = check_output(self.manifest(2), raw(rec(0, requirements=[{'text': None}]),
                                                    rec(1, coveredItems=[{}])), NORMAL)
        self.assertEqual([q['reason'] for q in result['quarantined']],
                         ['INVALID_REQUIREMENT', 'INVALID_coveredItems'])
        self.assertFalse(result['complete'])

    def test_count_match_but_duplicates_and_missing(self):
        recs = [rec(i) for i in range(90)] + [rec(0)] * 10
        r = check_output(self.manifest(100), raw(*recs), dict(NORMAL, completionMarker=True))
        self.assertEqual(r['returnedRecordCount'], 100)
        self.assertEqual(len(r['missingKeys']), 10)
        self.assertEqual(len(r['conflictedKeys']), 1)
        self.assertEqual(len(r['remainingKeys']), 11)
        self.assertFalse(r['complete'])
        self.assertIn('TRN-011', {d['kind'] for d in r['diagnostics']})

    def test_truncation_and_broken_record(self):
        text = raw(rec(0)) + json.dumps(rec(1))[:30]
        r = check_output(self.manifest(2), text, {'finishReason': 'length'})
        self.assertEqual(r['termination'], 'TRUNCATED')
        self.assertEqual(r['quarantined'][0]['reason'], 'SYNTAX')
        self.assertEqual(len(r['acceptedKeys']), 1)
        self.assertEqual(len(r['remainingKeys']), 1)

    def test_parseable_unterminated_tail_is_not_accepted(self):
        text = raw(rec(0), rec(1)).rstrip('\n')
        result = check_output(self.manifest(2), text, NORMAL)
        self.assertEqual(result['acceptedKeys'], [tuple(exp(0)[k] for k in KEY_FIELDS)])
        self.assertEqual(result['quarantined'], [{'line': 2, 'reason': 'UNTERMINATED_RECORD'}])
        self.assertEqual(result['remainingKeys'], [tuple(exp(1)[k] for k in KEY_FIELDS)])
        self.assertFalse(result['complete'])
        self.assertTrue(check_output(self.manifest(2), text + '\n', NORMAL)['complete'])

    def test_unknown_finish_not_normal(self):
        r = check_output(self.manifest(1), raw(rec(0)), None)
        self.assertEqual(r['termination'], 'UNKNOWN')
        self.assertFalse(r['complete'])
        self.assertEqual(len(r['acceptedKeys']), 1)

    def test_key_mismatch_version_pass_stale_attempt(self):
        recs = [rec(0, version='v0'), rec(1, passId='P2'), rec(2, attemptId='OLD')]
        r = check_output(self.manifest(3), raw(*recs), NORMAL)
        self.assertEqual(r['acceptedKeys'], [])
        self.assertEqual(len(r['unexpectedKeys']), 2)
        self.assertEqual(r['quarantined'][0]['reason'], 'SCOPE_MISMATCH_attemptId')
        self.assertEqual(len(r['remainingKeys']), 3)

    def test_negative_without_reason_and_empty(self):
        recs = [rec(0, result='NOT_APPLICABLE'), rec(1, requirements=[]),
                rec(2, result='NO_REQUIREMENT', reason='x', scope='s')]
        r = check_output(self.manifest(3), raw(*recs), NORMAL)
        self.assertEqual(len(r['quarantined']), 2)
        self.assertEqual(len(r['acceptedKeys']), 1)

    def test_missing_evidence(self):
        r = check_output(self.manifest(1), raw(rec(0, evidence=[])), NORMAL)
        self.assertEqual(r['quarantined'][0]['reason'], 'MISSING_EVIDENCE')

    def test_uncertain_is_returned_but_never_semantically_complete(self):
        r = check_output(self.manifest(1), raw(rec(0, result='UNCERTAIN', requirements=[])), NORMAL)
        self.assertEqual(r['returnedRecordCount'], 1)
        self.assertEqual(len(r['acceptedKeys']), 1)
        self.assertEqual(len(r['reviewKeys']), 1)
        self.assertFalse(r['complete'])
        self.assertEqual(diags(r, 'TRN-012')[0]['certainty'], 'UNKNOWN')
        reviewed = resolve_diagnostic(r, diags(r, 'TRN-012')[0]['diagnosticId'], 'DISMISSED', 'reviewer', 'reviewed')
        self.assertFalse(reviewed['complete'])
        self.assertEqual(len(reviewed['reviewKeys']), 1)

    def test_negative_reason_scope_and_source_are_checked(self):
        m = dict(self.manifest(1), sourceDigests={'OCC-0': 'sha256-0'})
        evidence = [{'occurrenceId': 'OCC-0', 'digest': 'sha256-0'}]
        bad = rec(0, result='NOT_APPLICABLE', reason='  ', scope='OCC-0', evidence=evidence)
        r = check_output(m, raw(bad), NORMAL)
        self.assertEqual(r['returnedRecordCount'], 1)
        self.assertEqual(r['quarantined'][0]['reason'], 'NEGATIVE_WITHOUT_REASON')
        bad['reason'], bad['scope'] = 'outside scope', 'OCC-OTHER'
        r = check_output(m, raw(bad), NORMAL)
        self.assertEqual(r['quarantined'][0]['reason'], 'NEGATIVE_SCOPE_MISMATCH')
        bad['scope'] = 'OCC-0'
        self.assertEqual(len(check_output(m, raw(bad), NORMAL)['acceptedKeys']), 1)

    def test_supplementary_excluded_and_duplicate_manifest_blocked(self):
        m = dict(self.manifest(1), expected=[exp(0), dict(exp(1), role='supplementary')])
        r = check_output(m, raw(rec(0), rec(1)), NORMAL)
        self.assertEqual(r['expectedCount'], 1)
        self.assertEqual(len(r['unexpectedKeys']), 1)
        self.assertFalse(r['complete'])
        r = safe_check_output(dict(m, expected=[exp(0), exp(0)]), raw(rec(0)), NORMAL)
        self.assertEqual(r['status'], 'BLOCKED')

    def test_idempotent_and_checker_failure_blocked(self):
        m, t = self.manifest(2), raw(rec(0))
        self.assertEqual(check_output(m, t, NORMAL), check_output(m, t, NORMAL))
        r = safe_check_output({'taskId': 'T'}, t, NORMAL)
        self.assertEqual(r['status'], 'BLOCKED')
        self.assertFalse(r['complete'])


def sem_manifest(entry_extra, n=1):
    return dict(S, expected=[dict(exp(i), **(entry_extra if i == 0 else {})) for i in range(n)])


def diags(r, kind=None):
    return [d for d in r['diagnostics'] if kind is None or d['kind'] == kind]


FIFO_CLAUSES = [{'id': 'C1', 'type': 'ACTION', 'text': 'Write受理時はPointerを更新'},
                {'id': 'C2', 'type': 'ACTION', 'text': '最終アドレスの場合は先頭に戻る'}]
RESET_CLAUSES = [{'id': 'C1', 'type': 'ACTION', 'text': 'Reset中はWriteを受理しない'},
                 {'id': 'C2', 'type': 'EXCEPTION', 'text': 'debug modeでは別規則', 'unresolvedRef': True}]


class SemanticFixtureTest(unittest.TestCase):
    def test_fifo_wrap_exception_is_semantic_candidate_not_structural(self):
        m = sem_manifest({'clauses': FIFO_CLAUSES})
        r = check_output(m, raw(rec(0, clauseRefs=['C1'])), NORMAL)
        self.assertEqual(len(r['acceptedKeys']), 1)
        self.assertEqual(r['remainingKeys'], [])
        d = diags(r, 'TRN-006')
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]['certainty'], 'SUSPECTED_SEMANTIC')
        self.assertEqual(d[0]['evidence']['clauseId'], 'C2')
        self.assertEqual(len(r['reviewKeys']), 1)
        self.assertFalse(r['complete'])
        self.assertTrue(r['structuralComplete'])

    def test_reset_exception_is_condition_candidate_and_unresolved_ref_unknown(self):
        m = sem_manifest({'clauses': RESET_CLAUSES})
        r = check_output(m, raw(rec(0, clauseRefs=['C1'])), NORMAL)
        d = diags(r, 'TRN-005')
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]['certainty'], 'UNKNOWN')
        self.assertTrue(d[0]['evidence']['unresolvedRef'])
        self.assertIn(tuple(d[0]['obligationKey']), r['reviewKeys'])

    def test_full_clause_coverage_has_no_candidate(self):
        m = sem_manifest({'clauses': FIFO_CLAUSES})
        r = check_output(m, raw(rec(0, clauseRefs=['C1', 'C2'])), NORMAL)
        self.assertEqual(diags(r), [])
        self.assertTrue(r['complete'])

    def test_missing_clause_mapping_is_unknown(self):
        r = check_output(sem_manifest({'clauses': FIFO_CLAUSES}), raw(rec(0)), NORMAL)
        self.assertEqual([d['certainty'] for d in diags(r, 'TRN-012')], ['UNKNOWN'])

    def test_without_clauses_denominator_provisional_no_candidate(self):
        r = check_output(sem_manifest({}), raw(rec(0)), NORMAL)
        self.assertEqual(diags(r), [])

    def test_table_rows_missing_when_row_level_obligations(self):
        m = dict(S, expected=[exp(i) for i in range(100)])
        r = check_output(m, raw(*[rec(i) for i in range(10)]), NORMAL)
        miss = diags(r, 'TRN-004')
        self.assertEqual(len(miss), 90)
        self.assertTrue(all(d['certainty'] == 'CONFIRMED_STRUCTURAL' for d in miss))
        self.assertEqual(r['counts']['remainingObligations'], 90)
        self.assertEqual(r['counts']['diagnostics'], 90)

    def test_table_as_single_obligation_representative_only(self):
        rows = ['ROW-%d' % i for i in range(100)]
        r = check_output(sem_manifest({'enumeratedItems': rows}), raw(rec(0, coveredItems=rows[:10])), NORMAL)
        d = diags(r, 'TRN-008')
        self.assertEqual(d[0]['certainty'], 'SUSPECTED_SEMANTIC')
        self.assertEqual(d[0]['evidence']['missingItemCount'], 90)
        self.assertEqual(r['remainingKeys'], [])
        self.assertEqual(r['counts'], {'diagnostics': 1, 'remainingObligations': 0, 'reviewObligations': 1})

    def test_table_single_obligation_without_enumeration_not_detected(self):
        r = check_output(sem_manifest({}), raw(rec(0, coveredItems=['ROW-0'])), NORMAL)
        self.assertEqual(diags(r), [])

    def test_warning_words_are_candidates_only_and_absence_proves_nothing(self):
        r = check_output(sem_manifest({}), raw(rec(0, requirements=['代表例のみ記載', 'other modes similarly'])), NORMAL)
        self.assertEqual(sorted(d['kind'] for d in r['diagnostics']), ['TRN-007', 'TRN-008'])
        self.assertTrue(all(d['certainty'] == 'SUSPECTED_SEMANTIC' and d['evidence']['standalone']
                            for d in r['diagnostics']))
        self.assertEqual(r['remainingKeys'], [])

    def test_multiple_clauses_in_one_requirement(self):
        reqs = [{'text': 'x', 'clauseRefs': ['C1', 'C2']}]
        r = check_output(sem_manifest({'clauses': FIFO_CLAUSES}), raw(rec(0, requirements=reqs, clauseRefs=['C1', 'C2'])),
                         NORMAL)
        self.assertEqual(len(diags(r, 'TRN-007')), 1)

    def test_independent_extraction_diff(self):
        m = sem_manifest({'clauses': FIFO_CLAUSES + [{'id': 'C3', 'type': 'TIMING'}],
                          'independent': {'passId': 'P2', 'clauseIds': ['C1', 'C2', 'C3']}})
        r = check_output(m, raw(rec(0, clauseRefs=['C1', 'C2'])), NORMAL)
        d = diags(r, 'TRN-012')
        self.assertEqual([x['evidence']['reason'] for x in d], ['CLAUSE_NOT_COVERED'])
        self.assertEqual(d[0]['evidence']['clauseId'], 'C3')

    def test_independent_diff_without_clause_list(self):
        m = sem_manifest({'clauses': [{'id': 'C1', 'type': 'ACTION'}], 'independent': {'passId': 'P2', 'clauseIds': ['C1', 'Z']}})
        r = check_output(m, raw(rec(0, clauseRefs=['C1'])), NORMAL)
        d = [x for x in diags(r, 'TRN-012') if x['evidence']['reason'] == 'INDEPENDENT_EXTRACTION_DIFF']
        self.assertEqual(d[0]['evidence']['independentPassId'], 'P2')

    def test_semantic_not_run_for_conflicted_records(self):
        m = sem_manifest({'clauses': FIFO_CLAUSES})
        r = check_output(m, raw(rec(0, clauseRefs=['C1']), rec(0, clauseRefs=['C1'])), NORMAL)
        self.assertEqual(diags(r, 'TRN-006'), [])
        self.assertEqual(len(r['remainingKeys']), 1)


class CertaintyStateTest(unittest.TestCase):
    def result(self):
        return check_output(sem_manifest({'clauses': FIFO_CLAUSES}), raw(rec(0, clauseRefs=['C1'])), NORMAL)

    def test_dismiss_clears_review_obligation(self):
        r = self.result()
        n = resolve_diagnostic(r, diags(r, 'TRN-006')[0]['diagnosticId'], 'DISMISSED', 'rev1', 'not required')
        d = diags(n, 'TRN-006')[0]
        self.assertEqual((d['certainty'], d['resolutionState']), ('DISMISSED', 'RESOLVED'))
        self.assertEqual(d['resolutionHistory'][0]['actor'], 'rev1')
        self.assertEqual(n['reviewKeys'], [])
        self.assertTrue(n['complete'])
        self.assertFalse(r['complete'])

    def test_confirmed_review_returns_obligation_to_remaining(self):
        r = self.result()
        n = resolve_diagnostic(r, diags(r, 'TRN-006')[0]['diagnosticId'], 'CONFIRMED_BY_REVIEW', 'rev1', 'omitted')
        self.assertEqual(len(n['remainingKeys']), 1)
        self.assertFalse(n['complete'])
        self.assertEqual(n['reviewKeys'], [])

    def test_structural_and_terminal_cannot_change(self):
        r = check_output(S | {'expected': [exp(0), exp(1)]}, raw(rec(0)), NORMAL)
        with self.assertRaises(ValueError):
            resolve_diagnostic(r, diags(r, 'TRN-004')[0]['diagnosticId'], 'DISMISSED', 'x', None)
        r = self.result()
        did = diags(r, 'TRN-006')[0]['diagnosticId']
        n = resolve_diagnostic(r, did, 'DISMISSED', 'x', None)
        with self.assertRaises(ValueError):
            resolve_diagnostic(n, did, 'SUSPECTED_SEMANTIC', 'x', None)
        with self.assertRaises(ValueError):
            resolve_diagnostic(r, did, 'DISMISSED', '', None)
        with self.assertRaises(ValueError):
            resolve_diagnostic(r, 'DIAG-999', 'DISMISSED', 'x', None)
        self.assertEqual(diags(r, 'TRN-006')[0]['certainty'], 'SUSPECTED_SEMANTIC')


def make_ledger(tmp, n=3):
    ledger = RunLedger(Path(tmp) / 'ledger.db', Path(tmp) / 'art')
    keys = [key_id(tuple(exp(i)[f] for f in KEY_FIELDS)) for i in range(n)]
    ledger.create_plan('P', 'pd', {'T': {'scope_digest': 's', 'obligations': keys}})
    return ledger, keys


def start_attempt(ledger):
    tid, att, gen = ledger.lease('w', 0, 100)
    ledger.start(att, gen)
    return att, gen


class CommitAndStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger, self.keys = make_ledger(self.tmp.name)
        self.addCleanup(self.ledger.close)
        self.store = OutputStore(Path(self.tmp.name) / 'out.db')
        self.addCleanup(self.store.close)

    def attempt(self, att, recs, finish=NORMAL, n=3):
        sc = {'taskId': 'T', 'attemptId': att}
        m = dict(sc, expected=[exp(i) for i in range(n)])
        text = raw(*[dict(r, **sc) for r in recs])
        return m, text, check_output(m, text, finish)

    def test_commit_valid_part_idempotent_and_remaining_separate(self):
        att, gen = start_attempt(self.ledger)
        m, text, res = self.attempt(att, [rec(0), rec(1)])
        self.assertEqual(self.store.save_check(m, text, NORMAL, res, 'cv1', usage={'out': 5}), 'SAVED')
        out = self.store.commit_valid_part(self.ledger, m, res, gen)
        self.assertEqual(out['status'], 'COMMITTED')
        self.assertEqual(len(out['committed']), 2)
        self.assertEqual(out['remaining'], [self.keys[2]])
        self.assertEqual(out['missingObligationCount'], 1)
        again = self.store.commit_valid_part(self.ledger, m, res, gen)
        self.assertTrue(again['idempotentReplay'])
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM results').fetchone()[0], 2)
        self.assertEqual(self.ledger.db.execute('SELECT state FROM tasks').fetchone()[0], 'PARTIAL')

    def test_retry_never_overwrites_old_result_and_stale_attempt_isolated(self):
        att1, gen1 = start_attempt(self.ledger)
        m1, t1, r1 = self.attempt(att1, [rec(0), rec(1)])
        self.store.commit_valid_part(self.ledger, m1, r1, gen1)
        old = self.ledger.db.execute('SELECT payload FROM results WHERE key=?', (self.keys[0],)).fetchone()[0]
        self.ledger.requeue('T')
        att2, gen2 = start_attempt(self.ledger)
        m2, t2, r2 = self.attempt(att2, [rec(0, requirements=['changed']), rec(2)])
        out = self.store.commit_valid_part(self.ledger, m2, r2, gen2)
        self.assertEqual(out['conflict'], [self.keys[0]])
        self.assertEqual(out['committed'], [self.keys[2]])
        self.assertEqual(self.ledger.db.execute('SELECT payload FROM results WHERE key=?', (self.keys[0],)).fetchone()[0], old)
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM conflicts').fetchone()[0], 1)
        late = OutputStore(Path(self.tmp.name) / 'other.db')
        self.addCleanup(late.close)
        iso = late.commit_valid_part(self.ledger, m1, r1, gen1)
        self.assertEqual(iso['status'], 'ISOLATED')
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM results').fetchone()[0], 3)

    def test_unexpected_conflicted_and_quarantined_not_committed(self):
        att, gen = start_attempt(self.ledger)
        m, text, res = self.attempt(att, [rec(0), rec(1), rec(1), rec(9)])
        text += json.dumps(rec(2))[:20]
        res = check_output(m, text, NORMAL)
        out = self.store.commit_valid_part(self.ledger, m, res, gen)
        self.assertEqual(out['committed'], [self.keys[0]])
        self.assertEqual(len(out['remaining']), 2)

    def test_blocked_checker_not_committed(self):
        att, gen = start_attempt(self.ledger)
        res = safe_check_output({'taskId': 'T'}, '', NORMAL)
        out = self.store.commit_valid_part(self.ledger, {'taskId': 'T', 'attemptId': att}, res, gen)
        self.assertEqual(out['status'], 'BLOCKED')
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM results').fetchone()[0], 0)

    def test_review_obligations_separate_from_remaining(self):
        att, gen = start_attempt(self.ledger)
        sc = {'taskId': 'T', 'attemptId': att}
        m = dict(sc, expected=[dict(exp(i), **({'clauses': FIFO_CLAUSES} if i == 0 else {})) for i in range(3)])
        res = check_output(m, raw(*[dict(rec(i), **sc, **({'clauseRefs': ['C1']} if i == 0 else {})) for i in range(3)]),
                           NORMAL)
        out = self.store.commit_valid_part(self.ledger, m, res, gen)
        self.assertEqual(out['remaining'], [])
        self.assertEqual(out['reviewObligations'], [self.keys[0]])
        self.assertEqual(out['diagnosticCount'], 1)

    def test_persisted_contract_and_diagnostics(self):
        att, gen = start_attempt(self.ledger)
        m, text, res = self.attempt(att, [rec(0)], finish=None)
        self.store.save_check(m, text, None, res, 'cv1')
        c = self.store.contract('T', att)
        self.assertEqual(c['raw_output'], text)
        self.assertEqual(c['raw_digest'], hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual((c['contract_version'], c['finish'], c['usage']), ('cv1', None, None))
        self.assertEqual(c['artifact_digest'], res['acceptedDigest'])
        self.assertEqual(c['checker_version'], CHECKER_VERSION)
        self.assertTrue(c['scope_digest'] and c['input_digest'])
        stored = self.store.diagnostics('T', att)
        self.assertEqual(len(stored), len(res['diagnostics']))
        self.assertEqual(stored[0]['input_result_digest'], res['inputResultDigest'])
        self.assertEqual(self.store.save_check(m, text, None, res, 'cv1'), 'UNCHANGED')
        with self.assertRaises(StoreError):
            self.store.save_check(m, text + ' ', None, res, 'cv1')

    def test_resolution_history_persisted(self):
        att, gen = start_attempt(self.ledger)
        sc = {'taskId': 'T', 'attemptId': att}
        m = dict(sc, expected=[dict(exp(0), clauses=FIFO_CLAUSES)])
        text = raw(dict(rec(0), **sc, clauseRefs=['C1']))
        res = check_output(m, text, NORMAL)
        self.store.save_check(m, text, NORMAL, res, 'cv1')
        did = res['diagnostics'][0]['diagnosticId']
        new = self.store.resolve(res, did, 'CONFIRMED_BY_REVIEW', 'rev', 'real omission', at='t1')
        self.assertEqual(self.store.diagnostics('T', att)[0]['certainty'], 'CONFIRMED_BY_REVIEW')
        h = self.store.history('T', att, did)
        self.assertEqual([(x['from_certainty'], x['to_certainty'], x['actor']) for x in h],
                         [('SUSPECTED_SEMANTIC', 'CONFIRMED_BY_REVIEW', 'rev')])
        self.assertEqual(len(new['remainingKeys']), 1)
        with self.assertRaises(ValueError):
            self.store.resolve(new, did, 'DISMISSED', 'rev')
        self.assertEqual(len(self.store.history('T', att, did)), 1)


class RequeuePolicyTest(unittest.TestCase):
    POL = dict(maxRetries=3, minSplitUnit=2, chunkSize=4, humanConfirmAfter=2)

    def result(self, n=10, got=4):
        return check_output(dict(S, expected=[exp(i) for i in range(n)]), raw(*[rec(i) for i in range(got)]), NORMAL)

    def test_requeue_set_equals_remaining(self):
        r = self.result()
        p = plan_requeue_set(r, self.POL, 'SC', 'rev1')
        self.assertEqual(p['requeueKeys'], sorted(key_id(k) for k in r['remainingKeys']))
        self.assertEqual(len(p['requeueKeys']), 6)
        self.assertTrue(all(len(x['primary']) <= 4 for x in p['plans']))
        self.assertEqual(p['humanConfirmKeys'], [])

    def test_retry_limit_and_human_confirm_keep_set(self):
        r = self.result()
        ks = [key_id(k) for k in r['remainingKeys']]
        p = plan_requeue_set(r, self.POL, 'SC', 'rev1', attempts={ks[0]: 2, ks[5]: 3})
        self.assertEqual(p['requeueKeys'], sorted(ks))
        self.assertIn(ks[0], p['humanConfirmKeys'])
        states = {x['state'] for x in p['plans']}
        self.assertIn('BLOCKED', states)
        self.assertTrue(any(x['approvalRequired'] for x in p['plans']))

    def test_policy_has_no_defaults_and_validates(self):
        with self.assertRaises(ValueError):
            requeue_policy(maxRetries=3)
        with self.assertRaises(ValueError):
            requeue_policy(maxRetries=3, minSplitUnit=5, chunkSize=2, humanConfirmAfter=1)
        with self.assertRaises(ValueError):
            plan_requeue_set(self.result(), {'maxRetries': 0}, 'SC', 'r')

    def test_semantic_candidates_go_to_reanalysis_not_requeue(self):
        r = check_output(sem_manifest({'clauses': FIFO_CLAUSES}, 2), raw(rec(0, clauseRefs=['C1'])), NORMAL)
        p = plan_requeue_set(r, self.POL, 'SC', 'rev1')
        self.assertEqual(len(p['requeueKeys']), 1)
        self.assertEqual(len(p['reanalysisKeys']), 1)
        self.assertNotIn(p['reanalysisKeys'][0], p['requeueKeys'])

    def test_reason_mapping_validated_by_scheduler(self):
        r = self.result()
        pol = dict(self.POL, trnToReason={'TRN-004': 'RTY-004'})
        p = plan_requeue_set(r, pol, 'SC', 'rev1')
        self.assertEqual({c for x in p['plans'] for c in x['reasonCodes']}, {'RTY-004'})
        with self.assertRaises(ValueError):
            plan_requeue_set(r, dict(self.POL, trnToReason={'TRN-004': 'BAD'}), 'SC', 'rev1')

    def test_no_remaining_gives_empty_plan(self):
        p = plan_requeue_set(self.result(3, 3), self.POL, 'SC', 'rev1')
        self.assertEqual((p['requeueKeys'], p['plans']), ([], []))


class ScaleOracleTest(unittest.TestCase):
    def test_small_scale_matches_independent_oracle(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import benchmark_output_completeness as bench
        got, oracle, plan, _, _ = bench.run(20)
        self.assertEqual(got, oracle)
        self.assertEqual(len(plan['requeueKeys']), oracle['remaining'])


class ExistingModuleIntegrationTest(unittest.TestCase):
    def test_model_result_finish_and_usage(self):
        from providers import ModelResult
        mr = ModelResult(requestId='r', status='ok', usage={'out': 9}, finishReason='length')
        f = finish_from_model_result(mr)
        r = check_output(dict(S, expected=[exp(0)]), '', f)
        self.assertEqual(r['termination'], 'TRUNCATED')
        self.assertEqual(f['usage'], {'out': 9})
        none = finish_from_model_result(ModelResult(requestId='r', status='ok'))
        self.assertEqual(check_output(dict(S, expected=[exp(0)]), '', none)['termination'], 'UNKNOWN')

    def test_truncating_reasons_cover_provider_vocabulary_in_source(self):
        text = (Path(__file__).resolve().parents[2] / 'src/sael/ai/providers.py').read_text(encoding='utf-8')
        self.assertIn('finishReason', text)
        for reason in ('length', 'max_tokens'):
            self.assertIn(reason, TRUNCATING_REASONS)

    def test_diagnostic_record_has_spec_fields(self):
        r = check_output(dict(S, expected=[exp(0)]), '', NORMAL)
        d = diags(r, 'TRN-004')[0]
        for f in ('diagnosticId', 'taskId', 'attemptId', 'kind', 'certainty', 'expectedObligationRef',
                  'sourceOccurrenceId', 'perspectiveId', 'evidence', 'action', 'resolutionState', 'checkerVersion',
                  'inputResultDigest'):
            self.assertIn(f, d)
        self.assertEqual(d['expectedObligationRef'], key_id(('OCC-0', 'PER-1', 'v1', 'P1')))
        self.assertEqual(d['certainty'], 'CONFIRMED_STRUCTURAL')


if __name__ == '__main__':
    unittest.main()

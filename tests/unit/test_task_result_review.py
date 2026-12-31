import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sael.review import task_result_review as review
from sael.verification.run_ledger import RunLedger


class TaskResultReviewTests(unittest.TestCase):
    def test_review_is_bound_to_result_and_policy(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = RunLedger(root / 'ledger.sqlite3')
            try:
                ledger.create_plan('P', 'digest', {'T': dict(scope_digest='s', obligations=['K'])})
                _, attempt, gen = ledger.lease('worker', 0, 10)
                ledger.start(attempt, gen)
                ledger.stage_result(attempt, {'K': json.dumps(dict(outputRecord={'x': 1}, evidence=['ref']))})
                ledger.commit_result(attempt, gen)
                ledger.db.execute('CREATE TABLE structured_checks(attempt TEXT PRIMARY KEY)')
                ledger.db.execute('INSERT INTO structured_checks VALUES (?)', (attempt,))
                policy = root / '.sael/human-review-policy.json'
                policy.parent.mkdir()
                config = dict(revision='1', actors={'reviewer': ['R', 'PLAN_CLOSER']}, families={
                    'AI_RESULT': dict(kind='REV-H001', roles=['R'], evidence=['VALIDATED_RESULT', 'SOURCE_REFS'])})
                policy.write_text(json.dumps(config), encoding='utf8')
                target = review.inspect(root, ledger, 'T', 'K')['target']
                config['targetAuthors'] = {target: 'author'}
                policy.write_text(json.dumps(config), encoding='utf8')
                args = dict(actor='reviewer', decision='APPROVE', reason='checked', version=0, request_key='req')
                preview = review.decide(root, ledger, 'T', 'K', **args)
                result = review.decide(root, ledger, 'T', 'K', **args, preview=preview['previewDigest'], commit=True)
                self.assertEqual(result['state'], 'APPROVED')
                self.assertEqual(review.approval_summary(root, ledger, 'P')['approved'], 1)
                config['targetAuthors']['other-target'] = 'another-author'
                policy.write_text(json.dumps(config), encoding='utf8')
                self.assertEqual(review.inspect(root, ledger, 'T', 'K')['state'], 'APPROVED')
                close = review.closure(root, ledger, 'P', actor='reviewer', reason='complete')
                self.assertTrue(close['eligible'])
                config['revision'] = '2'
                policy.write_text(json.dumps(config), encoding='utf8')
                self.assertEqual(review.inspect(root, ledger, 'T', 'K')['state'], 'PENDING')
                self.assertEqual(review.approval_summary(root, ledger, 'P')['approved'], 0)
                with self.assertRaises(ValueError):
                    review.closure(root, ledger, 'P', actor='reviewer', reason='complete',
                                   preview=close['previewDigest'], commit=True)
                config['revision'] = '1'
                policy.write_text(json.dumps(config), encoding='utf8')
                review.closure(root, ledger, 'P', actor='reviewer', reason='complete',
                               preview=close['previewDigest'], commit=True)
                self.assertEqual(ledger.db.execute('SELECT state FROM plans').fetchone()[0], 'CLOSED')
            finally:
                ledger.close()

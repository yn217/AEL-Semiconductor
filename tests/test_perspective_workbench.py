import sqlite3
import unittest

import extraction_perspectives as model
from perspective_workbench import SCHEMA, import_results, page


class PerspectiveWorkbenchTest(unittest.TestCase):
    def test_filters_keep_whole_and_filtered_denominators(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        scope = dict(coverageScopeId='S', generation=1, entries=[
            dict(occurrenceId='O1', sourceId='D', processingRole='PRIMARY', chapter='C1', ip='IP1'),
            dict(occurrenceId='O2', sourceId='D', processingRole='PRIMARY', chapter='C2', ip='IP1')])
        result = dict(scopeId='S', occurrenceId='O1', perspectiveId='PER-001', perspectiveRevision=1,
                      inputDigest='hash', processingState='COMPLETE', disposition='EXTRACTED',
                      requirementRefs=['R'], reviewState='PENDING',
                      sourceEvidence=[dict(quote='read', locatorRef='L1')])
        import_results(db, scope, model.common_library(), [result], dict(O1=dict(hash='hash', text='read')))
        data = page(db, scope, perspective='PER-001', chapter='C1', ip='IP1', state='REVIEW_PENDING')
        self.assertEqual((data['overallExpected'], data['filteredExpected'], data['total']), (60, 1, 1))
        missing = page(db, scope, perspective='PER-001', state='UNPROCESSED')
        self.assertEqual((missing['filteredExpected'], missing['total']), (2, 1))
        self.assertEqual(missing['items'][0]['occurrenceId'], 'O2')
        with self.assertRaises(ValueError):
            page(db, scope, state='INVALID')

    def test_bound_import_and_page(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        scope = dict(coverageScopeId='S', generation=1, denominatorState='PROVISIONAL',
                     entries=[dict(occurrenceId='O', sourceId='D', processingRole='PRIMARY')])
        result = dict(scopeId='S', occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1,
                      inputDigest='hash', processingState='COMPLETE', disposition='EXTRACTED',
                      requirementRefs=['R'], sourceEvidence=[dict(quote='read', locatorRef='L1')],
                      reviewState='PENDING')
        bindings = dict(O=dict(hash='hash', text='read is allowed'))
        self.assertEqual(import_results(db, scope, model.common_library(), [result], bindings), 1)
        data = page(db, scope, limit=2)
        self.assertEqual(data['expected'], 30)
        self.assertEqual(data['summary']['processed'], 1)
        self.assertEqual(data['summary']['requirementCount'], 1)
        self.assertEqual(data['items'][0]['result']['requirementRefs'], ['R'])
        self.assertIsNone(data['items'][1]['result'])
        with self.assertRaises(ValueError):
            import_results(db, scope, model.common_library(), [dict(result, inputDigest='wrong')], bindings)

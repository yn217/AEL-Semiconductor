from copy import deepcopy
import sqlite3
import unittest

import extraction_perspectives as model
from perspective_workbench import SCHEMA, import_results, page


class PerspectiveContractIntegrityTests(unittest.TestCase):
    def test_contract_changes_increment_revision_and_protect_identity(self):
        original = model.common_library()
        changed = model.change_perspective(original, 'PER-024', 'New required evidence',
                                           requiredFields=['condition', 'behavior', 'sourceEvidence', 'clock'])
        self.assertEqual(changed['perspectives']['PER-024']['revision'], 2)
        self.assertEqual(changed['history'][-1]['before']['revision'], 1)
        self.assertNotEqual(model.library_digest(original), model.library_digest(changed))
        for update in (dict(lifecycle='DISABLED'), dict(namespace='project'), dict(revision=1)):
            with self.assertRaises(ValueError):
                model.change_perspective(original, 'PER-024', 'bypass', **update)
        disabled = model.disable_perspective(original, 'PER-024', 'reason', 'scope', 'reviewer', 1)
        result = dict(perspectiveId='PER-024', perspectiveRevision=1)
        self.assertEqual(model.stale_results([result], disabled), [result])

    def test_invalid_latest_attempt_never_counts_an_older_success(self):
        library = model.common_library()
        occurrences = [dict(occurrenceId='O')]
        first = dict(scopeId='S', occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1,
                     processingState='COMPLETE', disposition='NO_REQUIREMENT', reason='No explicit requirement',
                     reviewState='PENDING', requirementRefs=[], sourceEvidence=[])
        latest = dict(first, attempt=2, processingState='PARTIAL')
        checked = model.check_results('S', occurrences, library, [first, latest])
        self.assertNotIn(('S', 'O', 'PER-001', 1), checked['accepted'])
        self.assertIn(('S', 'O', 'PER-001', 1), checked['retryCandidates'])
        malformed = dict(first, attempt='2')
        self.assertIn('invalid_attempt', model.check_results('S', occurrences, library, [malformed])['invalid'][0]['errors'])

    def test_persisted_same_revision_cannot_change_contract_and_rename_keeps_history(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        scope = dict(coverageScopeId='S', generation=1, entries=[dict(occurrenceId='O', sourceId='D', processingRole='PRIMARY')])
        result = dict(scopeId='S', occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1, inputDigest='h',
                      processingState='COMPLETE', disposition='NO_REQUIREMENT', reason='No explicit requirement',
                      reviewState='PENDING', requirementRefs=[], sourceEvidence=[])
        binding = dict(O=dict(hash='h', text='input'))
        library = model.common_library()
        import_results(db, scope, library, [result], binding)
        forged = deepcopy(library)
        forged['perspectives']['PER-001']['purpose'] = 'different contract'
        with self.assertRaises(ValueError):
            import_results(db, scope, forged, [result], binding)
        renamed = model.change_perspective(library, 'PER-001', 'rename', name='Normal behavior')
        import_results(db, scope, renamed, [result], binding)
        self.assertEqual(page(db, scope)['items'][0]['result']['disposition'], 'NO_REQUIREMENT')
        self.assertEqual(db.execute('SELECT COUNT(*) FROM library_history').fetchone()[0], 2)

    def test_library_change_carries_only_unchanged_bound_results(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        scope = dict(coverageScopeId='S', generation=1, entries=[dict(occurrenceId='O', sourceId='D', processingRole='PRIMARY')])
        results = [dict(scopeId='S', occurrenceId='O', perspectiveId=pid, perspectiveRevision=1, inputDigest='h',
                        processingState='COMPLETE', disposition='NO_REQUIREMENT', reason='No explicit requirement',
                        reviewState='PENDING', requirementRefs=[], sourceEvidence=[]) for pid in ('PER-001', 'PER-024')]
        binding = dict(O=dict(hash='h', text='input'))
        library = model.common_library()
        import_results(db, scope, library, results, binding)
        changed = model.change_perspective(library, 'PER-024', 'new question', question='New reset question')
        import_results(db, scope, changed, [], binding)
        items = page(db, scope, limit=30)['items']
        self.assertEqual(items[0]['result']['perspectiveId'], 'PER-001')
        self.assertIsNone(items[23]['result'])
        self.assertEqual(db.execute('SELECT COUNT(*) FROM result_carryover').fetchone()[0], 1)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM results').fetchone()[0], 3)


if __name__ == '__main__':
    unittest.main()

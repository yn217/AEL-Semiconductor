import unittest
import sqlite3

import ip_perspective_packs as packs
from ip_perspective_view import build_page
from ip_perspective_import import SCHEMA, import_results
import extraction_perspectives as common
import perspective_workbench as common_workbench


class IpPerspectiveViewTest(unittest.TestCase):
    def test_import_cannot_self_approve(self):
        with self.assertRaisesRegex(ValueError, 'independent human review'):
            import_results(None, {}, {}, {}, [dict(reviewState='APPROVED')], {})

    def test_common_results_and_pack_filter(self):
        scope = dict(coverageScopeId='C', snapshotId='S', profileId='P', decompositionDigest='D', generation=1,
                     entries=[dict(occurrenceId=o, sourceId='D', processingRole='PRIMARY') for o in ('O1','O2','O3')])
        manifest = dict(coverageScopeId='C', snapshotId='S', profileId='P', decompositionDigest='D', scopes=[
            dict(scopeId='fifo', status='confirmed', confirmedBy='reviewer', ipKinds=['fifo'],
                 profiles=['sync'], occurrences=['O1'])])
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(common_workbench.SCHEMA)
        result = dict(scopeId='C', occurrenceId='O1', perspectiveId='PER-001', perspectiveRevision=1,
                      inputDigest='hash', processingState='COMPLETE', disposition='EXTRACTED',
                      requirementRefs=['R'], reviewState='PENDING',
                      sourceEvidence=[dict(quote='read', locatorRef='L')])
        common_workbench.import_results(db, scope, common.common_library(), [result],
                                        dict(O1=dict(hash='hash', text='read')))
        registry = packs.load_packs()
        statements = []
        db.set_trace_callback(statements.append)
        page = build_page(scope, manifest, registry, pack_id='COMMON', limit=30, common_db=db)
        db.set_trace_callback(None)
        self.assertEqual(sum('JOIN results r' in sql for sql in statements), 1)
        self.assertEqual((page['total'], page['expected']), (30, 37))
        self.assertEqual(page['items'][0]['result']['requirementRefs'], ['R'])
        self.assertIn('IP-FIFO', page['packs'])
        ip_page = build_page(scope, manifest, registry, pack_id='IP-FIFO', limit=1, common_db=db)
        self.assertEqual(ip_page['total'], 7)
        self.assertEqual(ip_page['items'][0]['packId'], 'IP-FIFO')
        missing = build_page(scope, manifest, registry, limit=1, unassigned_offset=1)
        self.assertEqual((missing['unassignedCount'], missing['unassigned']), (2, ['O3']))
        self.assertIsNone(missing['nextUnassignedOffset'])

    def test_confirmed_scope_and_unassigned(self):
        scope = dict(coverageScopeId='C', snapshotId='S', profileId='P', decompositionDigest='D',
                     entries=[dict(occurrenceId='O1', processingRole='PRIMARY', locator={'page': 1}),
                              dict(occurrenceId='O2', processingRole='PRIMARY')])
        manifest = dict(coverageScopeId='C', snapshotId='S', profileId='P', decompositionDigest='D', scopes=[
            dict(scopeId='fifo', status='confirmed', confirmedBy='reviewer', ipKinds=['fifo'],
                 profiles=['sync'], occurrences=['O1'])])
        result = build_page(scope, manifest, packs.load_packs(), ip_scope='fifo', offset=30, limit=5)
        self.assertEqual(result['unassigned'], ['O2'])
        self.assertTrue(all(r['packId'] == 'IP-FIFO' for r in result['items']))
        self.assertEqual(result['items'][0]['locator'], {'page': 1})
        self.assertEqual(result['total'], 37)
        with self.assertRaises(ValueError):
            build_page(scope, dict(manifest, snapshotId='other'), packs.load_packs())
        scope['generation'] = 1
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        row = result['items'][0]
        evidence = dict(scopeId='fifo', occurrenceId='O1', packId=row['packId'], packRevision=row['revision'],
                        perspectiveId=row['perspectiveId'], inputDigest='hash', processingState='COMPLETE',
                        disposition='NO_REQUIREMENT', reason='No explicit rule', reviewState='PENDING')
        registry = packs.load_packs()
        summary = import_results(db, scope, manifest, registry, [evidence], dict(O1=dict(hash='hash', text='FIFO')))
        self.assertEqual(summary['processed'], 1)
        page = build_page(scope, manifest, registry, ip_scope='fifo', offset=30, limit=1, db=db)
        self.assertEqual(page['items'][0]['result']['disposition'], 'NO_REQUIREMENT')
        self.assertEqual(page['summary']['unapproved'], 1)

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_identity import SourceLedger, manifest_digest
import source_identity_view as view
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_identity import doc


class SourceIdentityViewTest(unittest.TestCase):
    def test_occurrence_evidence_pages_are_revision_bound(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / view.LEDGER
            path.parent.mkdir(parents=True)
            ledger = SourceLedger(path)
            try:
                a = doc([('P', 'PARAGRAPH', 'Reset holds one cycle', None)])
                b = doc([('P', 'PARAGRAPH', 'Reset holds two cycles', None)])
                ra, rb = ('A', manifest_digest(a)), ('B', manifest_digest(b))
                ledger.commit(ledger.preview('DOC', ra, a, 'a'), a, 'a')
                ledger.commit(ledger.preview('DOC', rb, b, 'b', ra), b, 'b')
                item = view.page(root, 'DOC', ra, rb)['items'][0]
                occurrence = item['occurrence_id']
                self.assertTrue(item['edges'])
                for _ in range(3):
                    ledger.db.execute('INSERT INTO lineage(document_id,from_occurrence,to_occurrence,relation,decision,'
                        'algorithm_version,evidence,decided_by,decided_at) SELECT document_id,from_occurrence,to_occurrence,'
                        'relation,decision,algorithm_version,evidence,decided_by,decided_at FROM lineage WHERE lineage_id=?',
                        (item['edges'][0]['lineage_id'],))
                ledger.db.commit()
                first = view.edge_page(root, 'DOC', ra, rb, 'new', occurrence, limit=2)
                second = view.edge_page(root, 'DOC', ra, rb, 'new', occurrence, after=first['next'], limit=2)
                self.assertEqual(len(first['items']) + len(second['items']), 4)
                self.assertIsNone(second['next'])
                with self.assertRaises(KeyError):
                    view.edge_page(root, 'DOC', rb, ra, 'new', occurrence)
            finally:
                ledger.close()

    def test_document_catalog_and_revision_pages_are_scoped(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / view.LEDGER
            path.parent.mkdir(parents=True)
            ledger = SourceLedger(path)
            try:
                ledger.db.executemany('INSERT INTO revisions VALUES (?,?,?,?,?,?)',
                    [(name, rev, 'a' * 64, 'b' * 64, 'c' * 64, 1.0)
                     for name in ('DOC-A', 'DOC-B', 'DOC-C') for rev in ('1', '2')])
                ledger.db.commit()
                first = view.document_page(root, 'DOC-', limit=2)
                self.assertEqual(first['documents'], ['DOC-A', 'DOC-B'])
                self.assertEqual(view.document_page(root, 'DOC-', first['next'])['documents'], ['DOC-C'])
                revisions = view.page(root, list_document='DOC-C')['revisions']
                self.assertEqual([r['document_id'] for r in revisions], ['DOC-C', 'DOC-C'])
            finally:
                ledger.close()

    def test_deleted_filter_is_bound_to_target_revision(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / view.LEDGER
            path.parent.mkdir(parents=True)
            ledger = SourceLedger(path)
            try:
                a = doc([('P', 'PARAGRAPH', 'Keep', None), ('Q', 'PARAGRAPH', 'Remove', None)])
                b = doc([('P', 'PARAGRAPH', 'Keep', None)])
                ra, rb, rc = ('A', manifest_digest(a)), ('B', manifest_digest(b)), ('C', manifest_digest(a))
                ledger.commit(ledger.preview('DOC', ra, a, 'a'), a, 'a')
                ledger.commit(ledger.preview('DOC', rb, b, 'b', ra), b, 'b')
                ledger.commit(ledger.preview('DOC', rc, a, 'c', ra), a, 'c')
                deleted = view.page(root, 'DOC', ra, rb, side='old', relation='DELETED')['items']
                self.assertEqual([x['text'] for x in deleted], ['Remove'])
                self.assertEqual(deleted[0]['edges'][0]['relation'], 'DELETED')
                self.assertEqual(view.page(root, 'DOC', ra, rc, side='old', relation='DELETED')['items'], [])
            finally:
                ledger.close()

    def test_split_and_merge_group_review_is_atomic(self):
        from source_identity import Conflict
        whole = [('A', 'PARAGRAPH', 'Write受理時はPointerを更新し、最終アドレスの場合は先頭に戻る。', None)]
        parts = [('B', 'PARAGRAPH', 'Write受理時はPointerを更新し、', None),
                 ('C', 'PARAGRAPH', '最終アドレスの場合は先頭に戻る。', None)]
        for old_rows, new_rows, relation in ((whole, parts, 'SPLIT'), (parts, whole, 'MERGED')):
            with self.subTest(relation=relation), TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = root / view.LEDGER
                path.parent.mkdir(parents=True)
                ledger = SourceLedger(path)
                try:
                    a, b = doc(old_rows), doc(new_rows)
                    ra, rb = ('A', manifest_digest(a)), ('B', manifest_digest(b))
                    ledger.commit(ledger.preview('DOC', ra, a, 'a'), a, 'a')
                    preview = ledger.preview('DOC', rb, b, 'b', ra)
                    self.assertTrue(any(e['relation'] == relation for e in preview['entries']))
                    ledger.commit(preview, b, 'b')
                    oid = ledger.db.execute("SELECT occurrence_id FROM occurrences WHERE revision_id='B' LIMIT 1").fetchone()[0]
                    plan = view.group_page(root, 'DOC', rb, oid)
                    self.assertEqual(plan['relation'], relation)
                    with self.assertRaises(Conflict):
                        ledger.resolve_group('DOC', rb, oid, plan['digest'], lambda: 'stale', 'reviewer', 'reason')
                    self.assertIsNone(ledger.db.execute("SELECT source_id FROM occurrences WHERE occurrence_id=?", (oid,)).fetchone()[0])
                    ids = ledger.resolve_group('DOC', rb, oid, plan['digest'], lambda: 'b', 'reviewer', 'reason')
                    self.assertEqual(len(ids), len(new_rows))
                    self.assertEqual(ledger.db.execute('SELECT count(*) FROM sources WHERE status=?', (relation,)).fetchone()[0], len(old_rows))
                    with self.assertRaises(Conflict):
                        ledger.resolve_group('DOC', rb, oid, plan['digest'], lambda: 'b', 'reviewer', 'reason')
                finally:
                    ledger.close()

    def test_review_requires_current_source_and_records_reason(self):
        import hashlib
        from source_identity import Conflict
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / view.LEDGER
            path.parent.mkdir(parents=True)
            spec = root / 'specs' / 'source.md'
            spec.parent.mkdir()
            spec.write_text('Hold two cycles', encoding='utf8')
            digest = hashlib.sha256(spec.read_bytes()).hexdigest()
            ledger = SourceLedger(path)
            try:
                a = doc([('P', 'PARAGRAPH', 'Hold one cycle', None)])
                ra = ('A', manifest_digest(a))
                ledger.commit(ledger.preview('DOC', ra, a, 'a'), a, 'a')
                b = doc([('P', 'PARAGRAPH', 'Hold two cycles', None)])
                rb = ('B', manifest_digest(b))
                ledger.commit(ledger.preview('DOC', rb, b, digest, ra), b, digest)
                old_id = ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='A'").fetchone()[0]
                occurrence = ledger.db.execute("SELECT occurrence_id FROM occurrences WHERE revision_id='B'").fetchone()[0]
                body = dict(document='DOC', revision='B', manifest=rb[1], localId='P', occurrenceId=occurrence,
                            sourceId=old_id, sourcePath='specs/source.md', actor='reviewer', reason='same requirement')
                model = SimpleNamespace(config={'roots': {'specs': ['specs']}})
                spec.write_text('changed', encoding='utf8')
                with self.assertRaises(Conflict):
                    view.review(root, model, body)
                self.assertIsNone(ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='B'").fetchone()[0])
                spec.write_text('Hold two cycles', encoding='utf8')
                self.assertEqual(view.review(root, model, body)['sourceId'], old_id)
                evidence = ledger.db.execute("SELECT evidence FROM lineage WHERE decision='HUMAN_CONFIRMED'").fetchone()[0]
                self.assertIn('same requirement', evidence)
                with self.assertRaises(Conflict):
                    view.review(root, model, body)
            finally:
                ledger.close()

    def test_paged_comparison_keeps_revision_edges_scoped(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / view.LEDGER
            path.parent.mkdir(parents=True)
            ledger = SourceLedger(path)
            try:
                rows = [('S', 'SECTION', 'Reset', None), ('P', 'PARAGRAPH', 'Hold on reset', 'S')]
                a = doc(rows)
                ra = ('A', manifest_digest(a))
                ledger.commit(ledger.preview('DOC', ra, a, 'hash-a'), a, 'hash-a')
                b = doc([rows[0], ('P', 'PARAGRAPH', 'Hold two cycles on reset', 'S')])
                rb = ('B', manifest_digest(b))
                ledger.commit(ledger.preview('DOC', rb, b, 'hash-b', ra), b, 'hash-b')
                c = doc([rows[0], ('P', 'PARAGRAPH', 'Hold three cycles on reset', 'S')])
                rc = ('C', manifest_digest(c))
                ledger.commit(ledger.preview('DOC', rc, c, 'hash-c', ra), c, 'hash-c')
                self.assertEqual(len(view.page(root)['revisions']), 3)
                first = view.page(root, 'DOC', ra, rb, limit=1)
                second = view.page(root, 'DOC', ra, rb, after=first['next'], limit=1)
                self.assertIsNone(second['next'])
                self.assertEqual(second['items'][0]['text'], 'Hold two cycles on reset')
                self.assertEqual(second['items'][0]['edges'][0]['otherText'], 'Hold on reset')
                reverse = view.page(root, 'DOC', ra, rb, side='old')
                self.assertTrue(all(e['otherText'] != 'Hold three cycles on reset'
                                    for item in reverse['items'] for e in item['edges']))
                with self.assertRaises(KeyError):
                    view.page(root, 'OTHER', ra, rb)
            finally:
                ledger.close()


if __name__ == '__main__':
    unittest.main()

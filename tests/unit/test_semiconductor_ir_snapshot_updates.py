from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import semiconductor_ir as ir


def type_node(nid, **extra):
    return dict(id=nid, kind='Type', layer='elaborated', snapshotId='s1', profileId='p1',
                origin=dict(adapter='test', version='1', inputDigest='a' * 64,
                            sourceSpans=[dict(artifactId='A', start=0, end=1)]),
                quality='complete', diagnosticRefs=[], widthState='known', width='1',
                signedness='unsigned', logicStates='4-state', unit=None, domain=None,
                dimensions=dict(packed=[dict(left=0, right=0)], unpacked=[]), **extra)


ARTIFACTS = {'A': dict(length=1)}


class SnapshotUpdateTest(unittest.TestCase):
    def test_record_field_type_change_invalidates_cached_dependents(self):
        leaf = type_node('T', typeKind='Bits')
        record = type_node('R', typeKind='Record', fields=[dict(name='f', typeRef='T', required=True)])
        old = ir.build_snapshot([leaf, record], 's1', 'p1', ARTIFACTS)
        new = ir.update_snapshot(old, remove=['T'])
        self.assertTrue(any(d['code'] == 'IR-REF' and d['nodeId'] == 'R' for d in new['diagnostics']))
        self.assertEqual(new.digest, ir.build_snapshot([record], 's1', 'p1', ARTIFACTS).digest)
        self.assertEqual(old['nodes']['R']['quality'], 'complete')

    def test_quarantined_input_survives_unrelated_update(self):
        old = ir.build_snapshot([None, {'id': []}], 's1', 'p1', ARTIFACTS)
        new = ir.update_snapshot(old, upsert=[type_node('T', typeKind='Bits')])
        self.assertIn('T', new['nodes'])
        self.assertIn('None', new['quarantined'])
        with self.assertRaises(ir.IRError):
            ir.update_snapshot(new, remove=[None])

    def test_concurrent_publications_use_distinct_temporary_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'snapshot.json'
            barrier = threading.Barrier(2)
            create = ir.tempfile.NamedTemporaryFile

            def synchronized_create(*args, **kwargs):
                file = create(*args, **kwargs)
                barrier.wait(timeout=10)
                return file

            with patch.object(ir.tempfile, 'NamedTemporaryFile', side_effect=synchronized_create), ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(ir.publish_snapshot, path, {'version': version}) for version in (1, 2)]
                self.assertEqual([job.result()['status'] for job in jobs], ['published', 'published'])
            self.assertIn(json.loads(path.read_text('utf8'))['version'], (1, 2))
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_snapshot_serializes_and_failed_publication_preserves_it(self):
        snap = ir.build_snapshot([type_node('T', typeKind='Bits')], 's1', 'p1', ARTIFACTS)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'snapshot.json'
            self.assertEqual(ir.publish_snapshot(path, snap)['status'], 'published')
            original = path.read_bytes()
            self.assertEqual(ir.publish_snapshot(path, {'new': True}, fail=True)['status'], 'failed')
            self.assertEqual(path.read_bytes(), original)

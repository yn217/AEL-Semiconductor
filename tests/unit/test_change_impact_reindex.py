"""PRD-011: compare independently reindexed spec, RTL and verification changes."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve
from sael.analysis.change_impact import compare, explain_page


class ChangeImpactReindexTest(unittest.TestCase):
    def test_each_source_change_reaches_its_links_without_approving_them(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.project = project
                server.state = state = serve.State(server)
                baseline = state.refresh()
                for artifact in ('ART-SPEC', 'ART-RTL', 'ART-SVA'):
                    with self.subTest(artifact=artifact):
                        path = project / baseline.records[artifact]['path']
                        original = path.read_bytes()
                        try:
                            if artifact == 'ART-SPEC':
                                # Change the registered requirement span. Appending a
                                # comment leaves all specification spans unchanged.
                                old = '受理されたwriteデータは'.encode('utf8')
                                new = '受理されたwrite入力は'.encode('utf8')
                                self.assertIn(old, original)
                                path.write_bytes(original.replace(old, new, 1))
                            else:
                                path.write_bytes(original + b'\n// change impact probe\n')
                            current = state.refresh()
                            rows = compare(baseline, current)
                            by_id = {row['id']: row for row in rows}
                            self.assertEqual(by_id[artifact]['change'], 'source_changed')
                            self.assertEqual(by_id[artifact]['requiredAction'], 'reparse')
                            linked = [r for r in rows if r['root'] == artifact and r['id'] != artifact]
                            self.assertTrue(linked, artifact)
                            self.assertTrue(any(r['kind'] in ('Trace', 'Requirement', 'VerificationPattern')
                                                for r in linked), artifact)
                            for row in linked:
                                if row['kind'] == 'Trace':
                                    self.assertEqual(row['requiredAction'], 'review')
                                if row['kind'] in ('VerificationPattern', 'EvidenceRun'):
                                    self.assertEqual(row['requiredAction'], 'retest')
                            explained = explain_page(rows, 0, len(rows))
                            self.assertTrue(any(r['dependencyPath']['steps'] for r in explained
                                                if r['root'] == artifact and r['id'] != artifact))
                        finally:
                            path.write_bytes(original)


if __name__ == '__main__':
    unittest.main()

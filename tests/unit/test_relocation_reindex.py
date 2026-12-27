"""Exercise relocation after real project reindexing and baseline pinning."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve


class RelocationReindexTest(unittest.TestCase):
    def test_insert_duplicate_delete_after_reindex(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.project = project
                server.state = state = serve.State(server)
                original = state.refresh()
                anchor_id, artifact = 'ANC-RTL-RD-ACCEPT', 'ART-RTL'
                anchor = original.records[anchor_id]
                span = anchor['snapshot']['span']
                source = original.sources[artifact]
                needle = source.range_text(span['startLine'], span['startColumn'],
                                           span['endLine'], span['endColumn'])
                state.archive.pin(artifact, source)
                rtl = project / original.records[artifact]['path']
                original_text = rtl.read_text(encoding='utf8')
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f'http://127.0.0.1:{server.server_port}/api/browse/'
                def relocate(snapshot):
                    with urlopen(base + snapshot + '/relocate-anchor/' + anchor_id, timeout=15) as response:
                        return json.load(response)
                try:
                    self.assertEqual(relocate(original.snapshot_id)['status'], 'candidate')
                    moved_text = '// inserted 1\n// inserted 2\n// inserted 3\n' + original_text
                    rtl.write_text(moved_text, encoding='utf8')
                    moved = state.refresh()
                    self.assertNotEqual(moved.snapshot_id, original.snapshot_id)
                    with self.assertRaises(HTTPError) as error:
                        relocate(original.snapshot_id)
                    self.assertEqual(error.exception.code, 409)
                    candidate = relocate(moved.snapshot_id)
                    self.assertEqual(candidate['status'], 'candidate')
                    self.assertTrue(candidate['candidateOnly'])
                    self.assertEqual(candidate['candidates'][0]['startLine'], span['startLine'] + 3)
                    self.assertEqual(moved.records[anchor_id]['snapshot'], anchor['snapshot'])
                    self.assertIn(anchor_id, moved.resolved)
                    self.assertEqual(moved.anchor_spans[anchor_id]['startLine'], span['startLine'] + 3)
                    # A logic edit at the same location must invalidate the old
                    # anchor even though the assignment name still exists.
                    self.assertIn('!empty', needle)
                    rtl.write_text(moved_text.replace(needle, needle.replace('!empty', 'empty')), encoding='utf8')
                    changed = state.refresh()
                    changed_candidate = relocate(changed.snapshot_id)
                    self.assertEqual(changed_candidate['status'], 'missing')
                    self.assertEqual(changed_candidate['candidates'], [])
                    self.assertTrue(changed_candidate['candidateOnly'])
                    self.assertIn(artifact, changed.stale)
                    self.assertTrue(any(d['ruleId'] == 'ANC-001' and d['entityId'] == anchor_id
                                        for d in changed.diagnostics))
                    self.assertNotIn(anchor_id, changed.resolved)
                    self.assertFalse(changed.trace_dock_index.anchors[anchor_id]['valid'])
                    self.assertEqual(changed.records[anchor_id]['snapshot'], anchor['snapshot'])
                    rtl.write_text(moved_text + '\n' + needle + '\n', encoding='utf8')
                    duplicate = state.refresh()
                    ambiguous = relocate(duplicate.snapshot_id)
                    self.assertEqual(ambiguous['status'], 'ambiguous')
                    self.assertTrue(ambiguous['candidateOnly'])
                    self.assertEqual(len(ambiguous['candidates']), 2)
                    self.assertNotIn(anchor_id, duplicate.resolved)
                    self.assertFalse(duplicate.trace_dock_index.anchors[anchor_id]['valid'])
                    rtl.write_text(moved_text.replace(needle, '/* removed anchor */'), encoding='utf8')
                    deleted = state.refresh()
                    missing = relocate(deleted.snapshot_id)
                    self.assertEqual(missing['status'], 'missing')
                    self.assertEqual(missing['candidates'], [])
                    self.assertTrue(missing['candidateOnly'])
                    self.assertNotIn(anchor_id, deleted.resolved)
                    self.assertFalse(deleted.trace_dock_index.anchors[anchor_id]['valid'])
                    self.assertEqual(missing['baselineHash'], source.hash)
                    # A fresh server state must recover the pinned baseline from disk.
                    restarted = serve.State(server)
                    server.state = restarted
                    restarted_model = restarted.refresh()
                    self.assertEqual(relocate(restarted_model.snapshot_id)['status'], 'missing')
                    baseline = (restarted.source_for(artifact, anchor['snapshot']['contentHash']) or
                                restarted.archive.get_normalized(artifact, anchor['snapshot']['contentHash']))
                    self.assertEqual(baseline.hash, source.hash)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)


if __name__ == '__main__':
    unittest.main()

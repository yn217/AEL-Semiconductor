"""#217: a changed specification range reaches only its linked requirements and traces."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


class SpecImpactHttp(unittest.TestCase):
    def test_changed_source_range_preserves_unrelated_links_and_records(self):
        with TemporaryDirectory() as directory:
            project = Path(directory) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project)
            state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765))
            before = model_loader.load(project)
            state.publish(before)
            spec = project / 'specs/fifo.md'
            text = spec.read_text(encoding='utf-8')
            lines = text.splitlines(keepends=True)
            self.assertIn('FIFO', lines[30])
            lines[30] = lines[30].replace('FIFO', 'LIFO', 1)
            spec.write_text(''.join(lines), encoding='utf-8')
            anchor_path = project / '.sael/anchors/ANC-SPEC-001.json'
            anchor = json.loads(anchor_path.read_text(encoding='utf-8'))
            span = anchor['snapshot']['span']
            quote = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            anchor['locator']['textHash'] = hashlib.sha256(quote.encode('utf-8')).hexdigest()
            anchor['snapshot']['contentHash'] = hashlib.sha256(spec.read_bytes()).hexdigest()
            anchor_path.write_text(json.dumps(anchor, ensure_ascii=False), encoding='utf-8')
            after = model_loader.load(project)
            state.publish(after)
            self.assertIn('ANC-SPEC-001', after.resolved)
            original_records = json.dumps(after.records, sort_keys=True, ensure_ascii=False)

            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass

            with serve.ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.project, server.state = project, state
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = (f'http://127.0.0.1:{server.server_port}/api/v1/change-impact'
                           f'?snapshot={after.snapshot_id}&baseline={before.snapshot_id}')
                    with urlopen(Request(url, headers={'X-SAEL-Session': state.token}), timeout=30) as response:
                        page = json.load(response)
                    rows = {row['id']: row for row in page['items'] if row['kind'] in ('Requirement', 'Trace')}
                    expected = {'REQ-FIFO-001', 'TR-RTL-001', 'TR-VP-001-01-001',
                                'TR-VP-004-01-001', 'TR-VP-006-01-001',
                                'TR-CP-006-01-CP-01', 'TR-CP-006-01-CP-02',
                                'TR-ST-SB-FIFO-006-01', 'TR-SB-FIFO-004-01-CP-02',
                                'TR-CP-001-01-CP-02', 'TR-SB-FIFO-001-01-CP-01',
                                'TR-SB-FIFO-006-01-CP-03', 'TR-CP-004-01-CP-02',
                                'TR-SB-FIFO-006-01-CP-01', 'TR-SB-FIFO-004-01-CP-03',
                                'TR-SB-FIFO-004-01-CP-01', 'TR-SB-FIFO-006-01-CP-02',
                                'TR-ST-SB-FIFO-004-01', 'TR-ST-SB-FIFO-001-01',
                                'TR-SB-FIFO-001-01-CP-02'}
                    self.assertEqual(set(rows), expected,
                                     {key: rows[key]['reasonPath'] for key in set(rows) - expected})
                    self.assertEqual(rows['REQ-FIFO-001']['requiredAction'], 'review')
                    self.assertEqual(json.dumps(after.records, sort_keys=True, ensure_ascii=False), original_records)
                finally:
                    server.shutdown()
                    thread.join()


if __name__ == '__main__':
    unittest.main()

"""REM-036 / FX-01, FX-02: async_fifo requirement -> RTL / SVA spans through the real `sael.py inspect` entry."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'examples/async_fifo'
FILES = {'ART-RTL': PROJECT / 'rtl/async_fifo.sv', 'ART-SVA': PROJECT / 'verif/async_fifo_sva.sv'}


def inspect(entity, project=PROJECT):
    result = subprocess.run([sys.executable, 'sael.py', '--project', str(project), '--format', 'json',
                             'inspect', entity], cwd=ROOT, capture_output=True, text=True,
                            encoding='utf8', timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)['data']


def span_text(lines, span):
    chunk = lines[span['startLine'] - 1:span['endLine']]
    chunk[-1] = chunk[-1][:span['endColumn'] - 1]
    chunk[0] = chunk[0][span['startColumn'] - 1:]
    return '\n'.join(chunk)


def link_texts(entity, relation, project=PROJECT, files=FILES):
    out = []
    for link in inspect(entity, project)['links']:
        if link['relation'] != relation:
            continue
        for s in link['spans']:
            lines = files[s['artifactId']].read_text(encoding='utf-8').split('\n')
            out.append(span_text(lines, s['span']))
    return out


class AsyncFifoWorkbenchTrace(unittest.TestCase):
    def test_fx01_sync_stage_spans_cover_both_directions(self):
        data = inspect('REQ-AF-003')
        self.assertIn('2段同期', data['record']['statement'])
        impl = '\n'.join(link_texts('REQ-AF-003', 'implemented_by'))
        for needle in ('wq2_rgray <= wq1_rgray', 'rq2_wgray <= rq1_wgray'):
            self.assertIn(needle, impl)
        self.assertTrue(link_texts('REQ-AF-003', 'verified_by'))
        for link in data['links']:
            self.assertEqual(link['resolutionState'], 'resolved')
            self.assertEqual(link['reviewState'], 'proposed')

    def test_fx02_full_is_write_domain_and_empty_is_read_domain(self):
        impl = link_texts('REQ-AF-004', 'implemented_by')
        full = [t for t in impl if 'full' in t]
        empty = [t for t in impl if 'empty' in t]
        self.assertEqual(len(full), 1)
        self.assertEqual(len(empty), 1)
        self.assertIn('wq2_rgray', full[0])
        self.assertNotIn('rq2_wgray', full[0])
        self.assertIn('rq2_wgray', empty[0])
        self.assertNotIn('wq2_rgray', empty[0])

    def test_no_run_evidence_is_claimed(self):
        self.assertFalse((PROJECT / '.sael/runs').exists())
        self.assertFalse((PROJECT / '.sael/evidence').exists())
        self.assertFalse(inspect('REQ-AF-003')['record']['lifecycle'] == 'approved')

    def test_modified_rtl_is_not_counted_as_current_trace(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'async_fifo'
            shutil.copytree(PROJECT, copy)
            rtl = copy / 'rtl/async_fifo.sv'
            rtl.write_text('// shifted\n' + rtl.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
            result = subprocess.run([sys.executable, 'sael.py', '--project', str(copy), '--format', 'json',
                                     'check'], cwd=ROOT, capture_output=True, text=True,
                                    encoding='utf8', timeout=60)
            report = json.loads(result.stdout)
            self.assertFalse(report['complete'])
            self.assertTrue(report['summary']['blocking'] or report['summary']['errors']
                            or any('stale' in d['message'].lower() or 'hash' in d['message'].lower()
                                   for d in report['diagnostics']), result.stdout[:1500])


if __name__ == '__main__':
    unittest.main()

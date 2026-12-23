import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TraceGraphExplorationTest(unittest.TestCase):
    def test_node_contract(self):
        r = subprocess.run(['node', 'tests/trace_graph_exploration.test.mjs'], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('ok', r.stdout)


    def test_view_contract(self):
        for script in ('tests/trace_graph.test.mjs', 'tests/trace_graph_view.test.mjs'):
            r = subprocess.run(['node', '--test', script], cwd=ROOT, capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))


if __name__ == '__main__':
    unittest.main()

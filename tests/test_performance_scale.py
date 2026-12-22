import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PerformanceScaleTests(unittest.TestCase):
    def test_node_contract_tests(self):
        r = subprocess.run(['node', '--test', 'tests/performance_scale.test.mjs'], cwd=ROOT,
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))


if __name__ == '__main__':
    unittest.main()

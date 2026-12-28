import tempfile
import unittest
from pathlib import Path

from tools.astra_source_benchmark import measure, synthetic


class AstraSourceBenchmarkTest(unittest.TestCase):
    def test_small_synthetic_and_crlf_oracles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.sv'
            synthetic(path, 600)
            result = measure(path, samples=20)
            self.assertTrue(result['correctnessVerified'])
            self.assertEqual(result['lines'], 601)
            self.assertEqual(result['repeatPass']['samples'], 20)
            path.write_bytes('abc\r\n日本語\r\nend'.encode('utf8'))
            self.assertEqual(measure(path, samples=10)['lines'], 3)

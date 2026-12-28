"""Directed data observations exercise the independent FIFO reference queue."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fifo_data_order_assessment import assess

TRACE = '''DATA_OBS 0 0 0 0 0 0 0 0 0
DATA_OBS 1 1 1 0 17 1 0 0 0
DATA_OBS 2 1 1 0 34 1 0 0 0
DATA_OBS 3 1 1 0 51 1 0 0 0
DATA_OBS 4 1 0 1 0 0 1 1 17
DATA_OBS 5 1 0 1 0 0 1 1 34
DATA_OBS 6 1 0 1 0 0 1 1 51'''


class DataOrderAssessmentTest(unittest.TestCase):
    def test_correct_data_and_valid(self):
        result = assess(TRACE)
        self.assertEqual(result['status'], 'conformant')
        self.assertEqual(result['evidence'][4]['expected']['rd_data'], 17)

    def test_valid_alone_does_not_hide_wrong_data(self):
        result = assess(TRACE.splitlines()[0] + '\n' + '\n'.join(TRACE.splitlines()[1:5]).replace(
            '0 0 1 1 17', '0 0 1 1 34'))
        self.assertEqual((result['status'], result['cycle'], result['signal'], result['expected'], result['observed']),
                         ('violating', 4, 'rd_data', 17, 34))

    def test_wrong_valid_and_incomplete_or_malformed_traces(self):
        result = assess(TRACE.replace('0 0 1 1 17', '0 0 1 0 17'))
        self.assertEqual(result['signal'], 'rd_valid')
        for trace in ('', '\n'.join(TRACE.splitlines()[:-1]), TRACE + '\n' + TRACE.splitlines()[0],
                      TRACE.replace('DATA_OBS 2', 'DATA_OBS 3'), TRACE.replace('17 1 0 0 0', '17 x 0 0 0')):
            with self.subTest(trace=trace):
                self.assertEqual(assess(trace)['status'], 'inconclusive')


if __name__ == '__main__':
    unittest.main()

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spec_expression import parse_condition


class SpecExpressionTest(unittest.TestCase):
    def test_precedence_and_spans(self):
        text = ' !empty && (count >= 2 || ready == 1\'b1) '
        root = parse_condition(text)
        self.assertEqual(root['kind'], 'and')
        self.assertEqual(root['left']['kind'], 'not')
        group = root['right']
        self.assertEqual(group['operand']['kind'], 'or')
        self.assertEqual(group['operand']['left']['kind'], 'ge')
        self.assertEqual(text.encode()[group['startByte']:group['endByte']].decode(),
                         '(count >= 2 || ready == 1\'b1)')

    def test_unknown_is_preserved(self):
        for text in ('', 'a = 1', 'a &&', '(a', "1'bF", 'a + b', '\u7a7aの場合'):
            with self.subTest(text=text):
                result = parse_condition(text)
                self.assertEqual(result['kind'], 'unknown')
                self.assertEqual(result['endByte'], len(text.encode()))
        self.assertEqual(parse_condition('!' * 40 + 'a')['kind'], 'unknown')

    def test_no_type_inference(self):
        root = parse_condition("x != 8'hff")
        self.assertEqual(root['left']['type'], 'unknown')
        self.assertEqual(root['right']['text'], "8'hff")

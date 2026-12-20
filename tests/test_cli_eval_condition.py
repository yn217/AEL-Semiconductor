"""#177 / REM-033: the five evaluator statuses are distinguishable at a product entry point, `sael eval-condition`.

Every case runs the real CLI in a child process; the exit code is 0 only for a defined value."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(condition, *bindings, cwd=None):
    args = [sys.executable, '-B', str(ROOT / 'sael.py'), '--format', 'json', 'eval-condition', condition]
    for item in bindings:
        args += ['--bind', item]
    done = subprocess.run(args, capture_output=True, text=True, encoding='utf8', cwd=cwd, timeout=60)
    return done.returncode, (json.loads(done.stdout) if done.stdout.strip() else None), done.stderr


class EvalConditionCli(unittest.TestCase):
    def test_each_status_has_its_own_status_and_code(self):
        cases = [
            (("a == 8'd5", "a=8'd5"), 0, 'value', None),
            (("a == 8'd5", "a=8'b0000x101"), 3, 'unknown', 'FOUR_STATE'),
            (("a == 8'd5",), 3, 'unknown', 'UNOBSERVED'),
            (("a + 1 == 2", "a=1"), 3, 'unsupported', 'UNSUPPORTED_SYNTAX'),
            (("a == 4'd5", "a=8'd5"), 3, 'error', 'WIDTH_MISMATCH'),
            (("a == 99999'd1", "a=1"), 3, 'limit', 'WIDTH_LIMIT'),
        ]
        for (args, code, status, diagnostic) in cases:
            with self.subTest(args=args):
                rc, body, _ = run(*args)
                self.assertEqual((rc, body['status']), (code, status), body)
                if diagnostic:
                    self.assertIn(diagnostic, [d['code'] for d in body['diagnostics']])
                else:
                    self.assertEqual(body['value'], {'type': 'Bool', 'value': True})

    def test_a_four_state_comparison_is_never_true_or_false(self):
        for text in ("a == 8'd5", "a != 8'd5", "a < 8'd5"):
            rc, body, _ = run(text, "a=8'b0000z101")
            self.assertEqual(body['status'], 'unknown', (text, body))
            self.assertNotIn('value', body)

    def test_three_valued_logic_through_the_cli(self):
        self.assertEqual(run('f && q', 'f=false')[1]['value'], {'type': 'Bool', 'value': False})     # false dominates
        self.assertEqual(run('t || q', 't=true')[1]['value'], {'type': 'Bool', 'value': True})
        self.assertEqual(run("t && (a == 8'd1)", 't=true', "a=8'bx")[1]['status'], 'unknown')

    def test_predicate_text_is_never_executed(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / 'ran'
            for text in (f"__import__('pathlib').Path(r'{marker}').write_text('x')",
                         f"open(r'{marker}', 'w')", f"a == 1 or exec(\"open(r'{marker}','w')\")"):
                rc, body, _ = run(text, 'a=1', cwd=temp)
                self.assertNotEqual(rc, 0)
                self.assertEqual(body['status'], 'unsupported', body)
            self.assertFalse(marker.exists(), 'the evaluator executed predicate text')

    def test_bad_bindings_are_refused_not_guessed(self):
        for binding in ('zzz', 'a=zzz', "a=8'd300", '=1', "a=99999'd1"):
            with self.subTest(binding=binding):
                rc, body, err = run('a', binding)
                self.assertEqual(rc, 2, (body, err))
        rc, body, err = run('a', 'a=1', 'a=2')
        self.assertEqual(rc, 2, err)                                           # duplicate binding


if __name__ == '__main__':
    unittest.main()

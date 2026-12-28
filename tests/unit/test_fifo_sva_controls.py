import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_decisions import (ROOT, SVA_CONTROLS, run, sva_control_detected,
                                sva_control_source)
from run_fifo_sim import prepare_sva


class SvaControlTest(unittest.TestCase):
    def test_controls_change_only_the_selected_property(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'adapter.sv'
            prepare_sva(ROOT / 'examples/sync_fifo/verif/fifo_sva.sv', dest)
            original = dest.read_text(encoding='utf8')
            for name, (label, before, after) in SVA_CONTROLS.items():
                changed, actual_label = sva_control_source(original, name)
                self.assertEqual(actual_label, label)
                self.assertEqual(changed, original.replace(before, after))
                with self.assertRaises(ValueError):
                    sva_control_source(changed, name)

    def test_only_expected_assertion_failure_counts(self):
        self.assertTrue(sva_control_detected('a_write_hold', -6,
                        'Assertion failed in TOP.a_write_hold: failed'))
        for code, output in ((0, 'Assertion failed in TOP.a_write_hold'),
                             (1, 'compiler failed'),
                             (1, 'Assertion failed in TOP.a_write_hold_extra'),
                             (1, 'Assertion failed in TOP.a_write_hold\nAssertion failed in TOP.other')):
            self.assertFalse(sva_control_detected('a_write_hold', code, output))

    def test_selectable_controls_run_after_unmodified_baseline(self):
        compiled = []

        def fake_run(command, **kwargs):
            if '--version' in command:
                return SimpleNamespace(returncode=0, stdout='Verilator 5.052', stderr='')
            if '--cc' in command:
                path = Path(command[command.index('--assert') + 1])
                compiled.append(path.read_text(encoding='utf8'))
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            if '-C' in command:
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            folder = kwargs['cwd'].name
            if folder == 'baseline':
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            name = folder.removeprefix('sva-').removesuffix('-control')
            label = SVA_CONTROLS[name][0]
            return SimpleNamespace(returncode=1, stdout=f'Assertion failed in TOP.{label}', stderr='')

        with ExitStack() as stack:
            stack.enter_context(patch('run_fifo_decisions.subprocess.run', side_effect=fake_run))
            stack.enter_context(patch('run_fifo_decisions.execution_environment', return_value={}))
            stack.enter_context(patch('run_fifo_decisions.decision_observations', return_value=[]))
            stack.enter_context(patch('run_fifo_decisions.decision_scoreboard', return_value={}))
            stack.enter_context(patch('run_fifo_decisions.baseline_passed', return_value=True))
            stack.enter_context(patch('fifo_data_order_assessment.assess', return_value={'status': 'conformant'}))
            report = run('verilator', 'make', sva_control_cases=['write-hold', 'memory-hold', 'write-hold'])
        self.assertTrue(report['passed'])
        self.assertEqual([r['mode'] for r in report['results']],
                         ['baseline', 'sva-write-hold-control', 'sva-memory-hold-control'])
        self.assertEqual(len(set(compiled)), 3)
        self.assertEqual(len({r['compiledSvaSha256'] for r in report['results']}), 3)

    def test_incompatible_modes_rejected(self):
        with self.assertRaises(ValueError):
            run('verilator', 'make', sva_control_cases=['write-hold'], sva_coverage=True)
        with self.assertRaises(ValueError):
            run('verilator', 'make', sva_control_cases=['write-hold'], mutations=True)


if __name__ == '__main__':
    unittest.main()

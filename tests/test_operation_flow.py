from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operation_flow import FlowError, Queue, carry_context, escape_target, shortcut_allowed, validate_bindings


class OperationFlowTests(unittest.TestCase):
    def test_save_and_next_advances_only_on_success(self):
        q = Queue.snapshot(['a', 'b', 'c'])
        self.assertEqual(q.save('k1', lambda: 'ok', advance=True)['current'], 'b')
        for bad in ('failed', 'conflict', 'stale'):
            r = q.save('k2', lambda bad=bad: bad, advance=True)
            self.assertEqual((r['result'], r['current'], r['draft']), (bad, 'b', 'kept'))
        with self.assertRaises(FlowError):
            q.save('k2', lambda: 'weird')
        self.assertEqual(q.current, 'b')

    def test_double_save_is_idempotent(self):
        q = Queue.snapshot(['a', 'b'])
        calls = []
        q.save('k', lambda: calls.append(1) or 'ok', advance=True)
        r = q.save('k', lambda: calls.append(1) or 'ok', advance=True)
        self.assertEqual((r['result'], len(calls), q.current), ('duplicate', 1, 'b'))

    def test_queue_order_fixed_when_new_items_appear(self):
        q = Queue.snapshot(str(i) for i in range(100))
        q.note_new('x')
        q.note_new('x')
        q.note_new('5')
        seen = []
        while q.current is not None:
            seen.append(q.current)
            q.save('k' + q.current, lambda: 'ok', advance=True)
        self.assertEqual(seen, [str(i) for i in range(100)])
        self.assertEqual(q.added, ['x'])
        with self.assertRaises(FlowError):
            q.save('late', lambda: 'ok')
        with self.assertRaises(FlowError):
            Queue.snapshot(['a', 'a'])

    def test_dangerous_actions_reject_single_key(self):
        with self.assertRaises(FlowError):
            validate_bindings({'approve': 'a'})
        with self.assertRaises(FlowError):
            validate_bindings({'save': 'Ctrl+S', 'undo': 'Ctrl+S'})
        self.assertEqual(validate_bindings({'save': 'Ctrl+S', 'approve': 'Ctrl+Enter'})['save'], 'Ctrl+S')

    def test_ime_input_and_editor_suppress_judgement_shortcuts(self):
        self.assertEqual(shortcut_allowed('save', {'composing': True}), (False, 'ime_composition'))
        self.assertEqual(shortcut_allowed('decide', {'in_input': True}), (False, 'editing_surface'))
        self.assertEqual(shortcut_allowed('approve', {'in_code_editor': True}), (False, 'editing_surface'))
        self.assertEqual(shortcut_allowed('approve', {'modal_open': True}), (False, 'modal_open'))
        self.assertEqual(shortcut_allowed('save', {'in_input': True}), (True, None))

    def test_escape_targets_topmost_only(self):
        self.assertEqual(escape_target(['palette', 'menu']), 'menu')
        self.assertIsNone(escape_target([]))

    def test_context_carries_identity_but_never_expected_value(self):
        src = {'project': 'P', 'snapshot': 'S', 'instance': 'fifo', 'condition': 'Full=1,RD=1,WR=1', 'rtl_WR_ACCEPT': 0}
        ctx = carry_context(src, anchor='fifo.md#L10', expected=0)
        self.assertEqual(ctx['instance'], 'fifo')
        self.assertEqual(ctx['anchor'], 'fifo.md#L10')
        self.assertIsNone(ctx['expected'])
        self.assertNotIn('rtl_WR_ACCEPT', ctx)


if __name__ == '__main__':
    unittest.main()

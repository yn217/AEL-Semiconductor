from pathlib import Path
import re
import unittest

CSS = (Path(__file__).resolve().parents[1] / 'viewer' / 'styles/style.css').read_text(encoding='utf-8')


def declarations(selector_part):
    """Declaration blocks of every rule whose selector list mentions selector_part."""
    return [body for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', CSS) if selector_part in selectors]


class DialogFormControlCssTests(unittest.TestCase):
    def test_the_global_splitter_input_rule_exists_so_the_override_is_needed(self):
        global_rule = [b for s, b in re.findall(r'(?m)^(input)\{([^{}]*)\}', CSS)]
        self.assertTrue(global_rule and 'writing-mode:vertical-lr' in global_rule[0] and 'height:100%' in global_rule[0])

    def test_dialog_checkboxes_and_selects_are_reset_to_normal_form_controls(self):
        for dialog in ('.decision-preview', '.interaction-preview'):
            blocks = [b for b in declarations(f'{dialog} :is(input,select)') if 'writing-mode' in b]
            self.assertTrue(blocks, dialog)
            body = blocks[-1]
            for needed in ('writing-mode:horizontal-tb', 'appearance:auto', 'height:auto', 'width:auto'):
                self.assertIn(needed, body, dialog + ' ' + needed)


class TextInputTests(unittest.TestCase):
    def test_text_inputs_keep_a_text_cursor_and_visible_borders(self):
        for dialog in ('.decision-preview', '.interaction-preview'):
            self.assertTrue([b for b in declarations(f'{dialog} input[type=text]') if 'cursor:text' in b], dialog)
            self.assertTrue([b for b in declarations(f'{dialog} :is(input,select):not([type=checkbox])') if 'border:' in b], dialog)


if __name__ == '__main__':
    unittest.main()

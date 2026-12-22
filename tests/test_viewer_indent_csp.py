import re
import unittest
from pathlib import Path

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'


class IndentGuideCsp(unittest.TestCase):
    """The served CSP blocks style attributes, so indent widths come from the stylesheet."""

    def test_every_indent_width_has_a_rule(self):
        css = (VIEWER / 'styles/style.css').read_text(encoding='utf-8')
        widths = re.findall(r'\.row\[data-indent="(\d+)"\]\{--code-indent:\1ch\}', css)
        self.assertEqual([int(w) for w in widths], list(range(4, 81, 4)))

    def test_app_markup_has_no_style_attribute(self):
        self.assertNotIn(' style="', (VIEWER / 'app/app.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

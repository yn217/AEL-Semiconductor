import unittest
from pathlib import Path
import re

import design_system as ds


class DesignSystemTests(unittest.TestCase):
    def test_viewer_palettes_match_and_have_contrast(self):
        self.assertEqual(ds.validate_palettes(), [])
        css = (Path(__file__).resolve().parents[2] / 'viewer/styles/style.css').read_text(encoding='utf-8')
        for theme, selector in [('dark', r':root\{color-scheme:dark;([^}]+)\}'),
                                ('light', r'\.light\{color-scheme:light;([^}]+)\}')]:
            match = re.search(selector, css)
            self.assertIsNotNone(match)
            properties = dict(part.split(':', 1) for part in match.group(1).split(';'))
            for key, value in ds.css_palette(theme).items():
                self.assertEqual(properties.get(key), value, (theme, key))

    def test_tokens_valid_and_contrast(self):
        self.assertEqual(ds.validate_tokens(), [])

    def test_semantic_tokens_reference_primitives(self):
        for ref in ds.SEMANTIC.values():
            self.assertIn(ref, ds.PRIMITIVE)

    def test_bad_token_reference_detected(self):
        ds.SEMANTIC["x.bad"] = "nope"
        try:
            self.assertTrue(any("x.bad" in e for e in ds.validate_tokens()))
        finally:
            del ds.SEMANTIC["x.bad"]

    def test_ledger_has_36_components(self):
        self.assertEqual(ds.validate_ledger(), [])
        self.assertEqual(len(ds.COMPONENTS), 36)
        self.assertEqual(ds.COMPONENTS["DS16"]["name"], "StatusBadge")
        self.assertEqual(ds.COMPONENTS["DS36"]["name"], "SettingsPanel")

    def test_incomplete_ledger_rejected(self):
        partial = dict(list(ds.COMPONENTS.items())[:35])
        self.assertTrue(ds.validate_ledger(partial))

    def test_contract_skeleton(self):
        c = ds.component_contract("DS13")
        self.assertIn("keyboard", c["fields"])
        self.assertIn("stale", c["states"])

    def test_status_badge_nine_independent_axes(self):
        badge = ds.status_badge(result="pass")
        self.assertEqual(len(badge), 9)
        self.assertEqual(badge["result"], "pass")
        self.assertEqual(badge["human_approval"], "unknown")
        with self.assertRaises(ValueError):
            ds.status_badge(overall="pass")

    def test_ai_candidate_is_not_approval(self):
        self.assertNotEqual(ds.ai_candidate_badge()["token"],
                            ds.ai_candidate_badge(True)["token"])
        self.assertEqual(ds.ai_candidate_badge("false")["token"], ds.ai_candidate_badge()["token"])


if __name__ == "__main__":
    unittest.main()

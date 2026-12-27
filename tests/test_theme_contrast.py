"""Check semantic text tokens against the Workbench's main surfaces."""
from pathlib import Path
import re
import unittest

CSS = (Path(__file__).resolve().parents[1] / "viewer/styles/style.css").read_text("utf8")


def rgb(value):
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def luminance(color):
    channels = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in color]
    return sum(v * w for v, w in zip(channels, (.2126, .7152, .0722)))


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)))
    return (y + .05) / (x + .05)


class ThemeContrastTest(unittest.TestCase):
    def test_semantic_text_and_highlight_surfaces(self):
        for theme in (":root", ".light"):
            block = re.search(re.escape(theme) + r"\{([^}]+)\}", CSS).group(1)
            tokens = {key: rgb(value) for key, value in re.findall(r"--([a-z-]+):(#[0-9a-fA-F]{6})", block)}
            highlight = tuple(.11 * a + .89 * b for a, b in zip(tokens["a"], tokens["panel"]))
            surfaces = [tokens[k] for k in ("bg", "panel", "bar")] + [highlight]
            for foreground in ("text", "dim", "a", "b", "c", "warn"):
                for surface in surfaces:
                    with self.subTest(theme=theme, foreground=foreground, surface=surface):
                        self.assertGreaterEqual(contrast(tokens[foreground], surface), 4.5)
            for foreground in ("text", "dim"):
                for surface in ("diff-added", "diff-removed"):
                    with self.subTest(theme=theme, foreground=foreground, surface=surface):
                        self.assertGreaterEqual(contrast(tokens[foreground], tokens[surface]), 4.5)


if __name__ == "__main__":
    unittest.main()

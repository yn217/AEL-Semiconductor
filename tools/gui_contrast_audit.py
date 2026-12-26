"""Audit the explicit sRGB theme tokens used by the viewer stylesheet.

This checks token pairs, not rendered overlays, opacity, or visual usability.
"""
import re


def contrast(foreground, background):
    def luminance(color):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("expected six-digit sRGB color")
        rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722)))
    a, b = sorted((luminance(foreground), luminance(background)))
    return (b + 0.05) / (a + 0.05)


def audit(css):
    results = []
    for theme, selector in (("dark", ":root"), ("light", ".light")):
        match = re.search(re.escape(selector) + r"\s*\{([^{}]*)\}", css)
        tokens = dict(re.findall(r"--([\w-]+)\s*:\s*(#[0-9a-fA-F]{6})(?=\s*[;}])", match.group(1) + "}")) if match else {}
        for fg, threshold in (("text", 4.5), ("dim", 4.5), ("a", 4.5), ("b", 4.5), ("c", 4.5), ("warn", 4.5), ("a", 3.0)):
            for bg in ("bg", "panel", "bar"):
                ratio = contrast(tokens[fg], tokens[bg]) if fg in tokens and bg in tokens else None
                results.append(dict(theme=theme, foreground=fg, background=bg, minimum=threshold,
                                    ratio=ratio, status="UNKNOWN" if ratio is None else "PASS" if ratio >= threshold else "FAIL"))
    return dict(pairs=results, status="PASS" if all(r["status"] == "PASS" for r in results) else "BLOCKED",
                scope="explicit theme tokens only; rendered contrast requires browser review")

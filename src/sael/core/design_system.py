"""GUI-027 design token and shared component ledger with contract validation.

Light and dark palettes are shared with the viewer CSS and checked for contrast.
"""
import re

PRIMITIVE = {
    "gray.50": "#F5F7FA", "white": "#FFFFFF", "gray.100": "#EDF1F5",
    "ink.900": "#17212F", "ink.700": "#46566A",
    "gray.200": "#D4DCE5", "gray.500": "#8493A5",
    "blue.50": "#E8F1FF", "blue.800": "#174B9B",
    "green.800": "#166534", "amber.800": "#854D0E", "red.700": "#B42318",
    "slate.600": "#475569", "purple.800": "#6B21A8",
}

SEMANTIC = {
    "surface.canvas": "gray.50", "surface.panel": "white", "surface.subtle": "gray.100",
    "text.primary": "ink.900", "text.secondary": "ink.700",
    "border.default": "gray.200", "border.strong": "gray.500",
    "selection.bg": "blue.50", "selection.fg": "blue.800",
    "status.pass": "green.800", "status.warning": "amber.800", "status.fail": "red.700",
    "status.unknown": "slate.600", "status.ai": "purple.800",
}

# Viewer palettes use the same semantic roles in both themes.
PALETTES = {
    "dark": {
        "surface.canvas": "#090F18", "surface.panel": "#101925", "surface.subtle": "#172433",
        "text.primary": "#E1EBF5", "text.secondary": "#9BAFC3",
        "border.default": "#29394B", "border.strong": "#70859A",
        "selection.bg": "#203B59", "selection.fg": "#80B5FF",
        "status.pass": "#6BE2B0", "status.warning": "#FFC671", "status.fail": "#F18D98",
        "status.unknown": "#9BAFC3", "status.ai": "#BBA6FF",
    },
    "light": {
        "surface.canvas": "#EDF2F6", "surface.panel": "#FFFFFF", "surface.subtle": "#F5F8FB",
        "text.primary": "#182738", "text.secondary": "#506379",
        "border.default": "#CAD6E0", "border.strong": "#68798C",
        "selection.bg": "#E8F1FF", "selection.fg": "#245C9C",
        "status.pass": "#166534", "status.warning": "#854D0E", "status.fail": "#B42318",
        "status.unknown": "#506379", "status.ai": "#6543B2",
    },
}


def css_palette(theme):
    """Return CSS custom properties for the selected semantic palette."""
    return {"--" + key.replace(".", "-"): value for key, value in PALETTES[theme].items()}


def validate_palettes():
    errors = []
    for theme, palette in PALETTES.items():
        for token, value in palette.items():
            if not re.fullmatch(r"#[0-9A-F]{6}", value):
                errors.append(f"{theme}: {token} invalid color")
        for fg in TEXT_TOKENS:
            for bg in TEXT_SURFACES:
                if contrast(palette[fg], palette[bg]) < 4.5:
                    errors.append(f"{theme}: {fg} on {bg}")
        for fg in TEXT_ON_SELECTION:
            if contrast(palette[fg], palette["selection.bg"]) < 4.5:
                errors.append(f"{theme}: {fg} on selection.bg")
        if contrast(palette["border.strong"], palette["surface.panel"]) < 3:
            errors.append(f"{theme}: border.strong")
    return errors


SCALES = {
    "space": [4, 8, 12, 16, 24, 32],
    "font": {"body": 14, "caption": 12, "code": 14, "heading": [16, 20]},
    "lineHeight": {"body": 1.5, "row": [28, 32, 40]},
    "radius": [4, 6, 8],
    "hitArea": {"default": 32, "compact": 24},
    "focusOutline": 2,
    "motionMs": [0, 100, 150],
}

TEXT_TOKENS = ("text.primary", "text.secondary", "selection.fg",
               "status.pass", "status.warning", "status.fail", "status.unknown", "status.ai")
TEXT_SURFACES = ("surface.canvas", "surface.panel", "surface.subtle")
TEXT_ON_SELECTION = ("text.primary", "selection.fg")

STATUS_AXES = ("spec_definition", "rtl_mapping", "semantic_match", "plan",
               "checker", "execution", "result", "evidence_freshness", "human_approval")

_NAMES = """ProjectHeader WorkflowBar NavigatorTree Breadcrumb SplitPane AuxiliaryDock DecisionBar
Button IconButton Menu/CommandPalette SearchBox FilterBar DataGrid ConditionMatrix CoverageMetric
StatusBadge EvidenceCard SourceViewer CodeViewer DiffViewer RelationOverlay DiagramViewer
WaveformViewer EventTimeline GraphViewer AIJudgmentPanel TaskQueue ReviewQueue DraftEditor
PreviewDialog InlineFeedback ProgressIndicator EmptyState ErrorBoundary SessionRestore SettingsPanel""".split()

CONTRACT_FIELDS = ("props", "events", "states", "keyboard", "accessibility",
                   "permission", "async", "performance", "fixture")

COMPONENTS = {f"DS{i:02d}": {"name": name} for i, name in enumerate(_NAMES, 1)}

REQUIRED_STATES = ("normal", "loading", "partial", "empty", "error", "stale",
                   "disabled", "permission", "keyboard", "longText", "large")


def resolve(token):
    return PRIMITIVE[SEMANTIC[token]]


def _channels(value):
    return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def luminance(value):
    lin = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in _channels(value)]
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


def validate_tokens():
    errors = []
    for name, ref in SEMANTIC.items():
        if ref not in PRIMITIVE:
            errors.append(f"{name}: unknown primitive {ref}")
    for name, value in PRIMITIVE.items():
        if not re.fullmatch(r"#[0-9A-F]{6}", value):
            errors.append(f"{name}: bad color {value}")
    for fg in TEXT_TOKENS:
        for bg in TEXT_SURFACES:
            if contrast(resolve(fg), resolve(bg)) < 4.5:
                errors.append(f"text contrast {fg} on {bg}")
    for fg in TEXT_ON_SELECTION:
        if contrast(resolve(fg), resolve("selection.bg")) < 4.5:
            errors.append(f"text contrast {fg} on selection.bg")
    # non-text meaningful element: strong border must reach 3:1 against panel
    if contrast(resolve("border.strong"), resolve("surface.panel")) < 3:
        errors.append("border.strong non-text contrast")
    return errors


def validate_ledger(components=None):
    components = COMPONENTS if components is None else components
    errors = []
    expected = [f"DS{i:02d}" for i in range(1, 37)]
    if sorted(components) != expected:
        errors.append("ledger must contain DS01..DS36 exactly")
    for cid, spec in components.items():
        if not spec.get("name"):
            errors.append(f"{cid}: missing name")
    return errors


def component_contract(cid):
    """Return the documentation contract skeleton a component must fill."""
    spec = COMPONENTS[cid]
    return {"id": cid, "name": spec["name"],
            "fields": list(CONTRACT_FIELDS), "states": list(REQUIRED_STATES)}


def status_badge(**axes):
    """Keep nine status axes independent; never collapse into one value."""
    unknown = set(axes) - set(STATUS_AXES)
    if unknown:
        raise ValueError(f"unknown axes: {sorted(unknown)}")
    return {axis: axes.get(axis, "unknown") for axis in STATUS_AXES}


def ai_candidate_badge(approved_by_human=False):
    """AI candidates and human approval use distinct tokens (T45)."""
    approved_by_human = approved_by_human is True
    return {"token": "status.pass" if approved_by_human else "status.ai",
            "label": "approved" if approved_by_human else "ai-candidate"}

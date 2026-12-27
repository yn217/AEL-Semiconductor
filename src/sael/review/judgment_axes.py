"""HUX-06/07/08/12 (#596): independent judgment axes and structured AI judgment.
Pure validation/presentation model. It never merges axes into one status and
never infers a verdict from RTL or from missing data."""

AXES = {
    "specDefinition": ("defined", "undefined", "ambiguous", "contradictory"),
    "rtlCorrespondence": ("present", "absent", "unchecked"),
    "semanticMatch": ("match", "mismatch", "indeterminate"),
    "verificationPattern": ("present", "insufficient", "not_created"),
    "checker": ("present", "insufficient", "unchecked"),
    "executionState": ("not_run", "run"),
    "result": ("pass", "fail", "indeterminate"),
    "evidenceFreshness": ("current", "stale"),
    "humanApproval": ("unreviewed", "approved", "rejected", "on_hold"),
}
AI_FIELDS = ("conclusion", "reason", "evidence", "counterEvidence", "unconfirmed", "nextAction")
AI_META = ("rawAnswer", "executedAt", "targetRevision", "source")

_COLOR = {"pass": "green", "match": "green", "current": "green", "approved": "green",
          "fail": "red", "mismatch": "red", "contradictory": "red", "rejected": "red",
          "stale": "orange", "ambiguous": "orange", "undefined": "orange",
          "insufficient": "orange", "indeterminate": "orange", "on_hold": "orange"}


def validate_axes(axes):
    """Return normalized axes; absent axes stay None (unknown), never defaulted to a pass-like value."""
    if not isinstance(axes, dict):
        raise ValueError("axes must be an object")
    unknown = set(axes) - set(AXES)
    if unknown:
        raise ValueError("unknown axes: " + ", ".join(sorted(unknown)))
    out = {}
    for name, allowed in AXES.items():
        value = axes.get(name)
        if value is not None and value not in allowed:
            raise ValueError("invalid value for %s: %r" % (name, value))
        out[name] = value
    if out["executionState"] == "not_run" and out["result"] in ("pass", "fail"):
        raise ValueError("result cannot be pass/fail while executionState is not_run")
    if out["result"] == "pass" and out["evidenceFreshness"] == "stale":
        raise ValueError("stale evidence cannot back a pass result")
    return out


def axis_display(name, value):
    """Text label plus colour; colour is never the only signal. Unknown stays grey."""
    if name not in AXES:
        raise ValueError("unknown axis")
    if value is None:
        return {"axis": name, "text": "未確認", "color": "gray"}
    if value not in AXES[name]:
        raise ValueError("invalid axis value")
    return {"axis": name, "text": value, "color": _COLOR.get(value, "gray")}


def validate_ai_judgment(record):
    """AI judgment needs conclusion/reason/evidence/counter-evidence/unconfirmed/next action plus provenance."""
    if not isinstance(record, dict):
        raise ValueError("AI judgment must be an object")
    missing = []
    for f in AI_FIELDS + AI_META:
        v = record.get(f)
        if v is None or v == "" or (v == [] and f not in ("counterEvidence", "unconfirmed")):
            missing.append(f)
    if missing:
        raise ValueError("missing AI judgment fields: " + ", ".join(missing))
    for f in ("evidence", "counterEvidence", "unconfirmed"):
        if not isinstance(record[f], list):
            raise ValueError(f + " must be a list")
    return dict(record, approvalState="unreviewed", color="purple")

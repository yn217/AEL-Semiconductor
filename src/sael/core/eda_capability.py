"""Read-only EDA adapter capability registry (EXT-152 candidate). Nothing is promoted to supported."""

REGISTRY = {
    ("ael-eda-csv", "1"): dict(adapterId="eda_report.normalize", artifactKind="csv", capability="measurement-import"),
    ("sarif", "2.1.0"): dict(adapterId="sarif_adapter.normalize", artifactKind="sarif", capability="diagnostic-import"),
}

_UNKNOWN_IDENTITY = frozenset({"", "unknown", "unspecified", "n/a", "none", "null", "-"})


def classify(tool_name, tool_version, format_id, format_version):
    """Return experimental or unsupported; supported needs an independent oracle, so is never returned."""
    base = dict(toolProduct=tool_name, toolVersion=tool_version, formatId=format_id, formatVersion=format_version)
    entry = (REGISTRY.get((format_id, format_version))
             if isinstance(format_id, str) and isinstance(format_version, str) else None)
    if entry is None:
        return dict(base, status="unsupported", code="EDA-152-E02", reason="unknown format or format version")
    if not all(isinstance(v, str) and v.strip().casefold() not in _UNKNOWN_IDENTITY
               for v in (tool_name, tool_version)):
        return dict(base, status="unsupported", code="EDA-152-E01", reason="tool product or version unknown")
    return dict(base, status="experimental", limitations="no independent oracle; format check only", **entry)

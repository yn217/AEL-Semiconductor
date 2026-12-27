"""38 §8.4 trace rows over the existing numeric view. No simulation is run."""
from . import datapath_numeric


def numeric_trace_view(snapshot, profile, formats, operations, stages, traces, reference_vectors=()):
    """Attach explicitly versioned, attributed scalar observations.

    One row has one format. Decimal strings preserve large integer values for
    the Viewer. Missing provenance or invalid values remain unknown.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)):
        return dict(status="unknown", reason="snapshot and profile required", traceRows=[])
    view = datapath_numeric.numeric_view(snapshot, profile, formats, operations, stages, reference_vectors)
    if view["status"] != "ok":
        return dict(view, traceRows=[])
    operation_ids = {o["id"] for o in view["operations"] if isinstance(o.get("id"), str)}
    rows, excluded = [], 0
    for trace in traces:
        if (not isinstance(trace, dict) or (trace.get("snapshotId"), trace.get("profileId")) != (snapshot, profile)
                or not isinstance(trace.get("operationRef"), str) or trace["operationRef"] not in operation_ids):
            excluded += 1
            continue
        width, signed, fraction = trace.get("width"), trace.get("signed"), trace.get("fractionBits")
        valid_format = (type(width) is int and 1 <= width <= 4096 and type(signed) is bool
                        and type(fraction) is int and 0 <= fraction <= width)
        row = dict(id=trace.get("id"), operationRef=trace.get("operationRef"),
                   width=width if valid_format else None, signed=signed if valid_format else None,
                   fractionBits=fraction if valid_format else None, sources={})
        values = trace.get("values") if isinstance(trace.get("values"), dict) else {}
        for name, kinds in (("input", ("input",)), ("intermediate", ("reference", "rtl")),
                            ("expected", ("spec", "reference")), ("actual", ("rtl",))):
            item = values.get(name)
            value = None
            if (valid_format and isinstance(item, dict) and item.get("kind") in kinds
                    and isinstance(item.get("sourceRef"), str) and item["sourceRef"].strip()
                    and type(item.get("value")) is int):
                n = item["value"]
                lo = -(1 << (width - 1)) if signed else 0
                hi = (1 << (width - 1)) - 1 if signed else (1 << width) - 1
                if lo <= n <= hi:
                    value = str(n)
                    row["sources"][name] = {"kind": item["kind"], "sourceRef": item["sourceRef"]}
            row[name] = value
        rows.append(row)
    return dict(view, traceRows=rows, excludedTraces=excluded)

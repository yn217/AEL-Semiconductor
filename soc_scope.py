"""REM-052 scope separation: per-area achievement for performance/power/DFT/RAS/chiplet/coherency.

Each area is judged only from its own records. No record, or a record without an executed pass
and executionRef, leaves the area unknown. Nothing is inferred from other areas or from the SoC pass.
"""
import soc_evaluation_fixture as fx

AREAS = ("performance", "power", "dft", "ras", "chiplet", "coherency")


def separate(records_by_area):
    """records_by_area: {area: [record,...]}; returns {area: achieved/excluded/unknown} per area."""
    unknown_areas = set(records_by_area) - set(AREAS)
    if unknown_areas:
        raise ValueError("unknown area: " + ", ".join(sorted(unknown_areas)))
    out = {}
    for area in AREAS:
        items = records_by_area.get(area, [])
        if not items:
            out[area] = dict(status="unknown", reason="no_records", achieved=[], excluded=[], unknown=[])
            continue
        s = fx.achievement_summary(items)
        status = "achieved" if s["achieved"] and not s["unknown"] and not s["excluded"] else \
            "partial" if s["achieved"] else "unknown"
        out[area] = dict(status=status, reason=None, **s)
    return out

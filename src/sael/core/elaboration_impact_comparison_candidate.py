"""92 §8.5 comparison of staged invalidation against full re-analysis.

Semantic digests must come from independently completed full elaborations.
This candidate never transfers approvals or enables incremental publication.
"""
from . import elaborated_design


def compare_full_impact(stored, new_inputs, before_digests, after_digests, *,
                        full_results_complete=False, current_items=None, traces=None):
    impact = elaborated_design.change_impact(stored, new_inputs, current_items=current_items, traces=traces)
    result = dict(impact=impact, comparison="unknown", missedPaths=[],
                  approvalTransferred=False, incrementalEnabled=False)
    if not full_results_complete or not isinstance(before_digests, dict) or not isinstance(after_digests, dict):
        return result
    if any(not isinstance(v, str) or not v.strip()
           for table in (before_digests, after_digests) for v in table.values()):
        return result
    changed = {p for p in before_digests.keys() | after_digests.keys()
               if before_digests.get(p) != after_digests.get(p)}
    affected = set(impact.get("affectedPaths") or ())
    missed = sorted(changed - affected)
    result.update(comparison="mismatch" if missed else "matched",
                  changedPaths=sorted(changed), missedPaths=missed)
    return result

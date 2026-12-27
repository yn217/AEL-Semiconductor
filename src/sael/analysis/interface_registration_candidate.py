"""39 §7.3 bridge from interface exploration to existing 33–35/09 candidates."""
from . import interface_contract_exploration as exploration
from sael.combination import decision_table
from sael.verification import coverage_report


def interface_registration_preview(table_id, channels, *, snapshot, profile, selected_ids,
                                   obligation_mapping, known_obligations, not_applicable=None,
                                   pair_clauses=None):
    """Build local candidate rows only for explicitly selected, expandable cases."""
    if not all(isinstance(v, str) and v.strip() for v in (table_id, snapshot, profile)):
        raise ValueError("table, snapshot and profile required")
    channels = list(channels)
    known_obligations = set(known_obligations)
    items = exploration.explore(channels, profile, snapshot=snapshot,
                                not_applicable=not_applicable, pair_clauses=pair_clauses)
    by_id = {item["id"]: item for item in items}
    selected = list(selected_ids)
    if len(set(selected)) != len(selected) or any(
            ref not in by_id or by_id[ref]["status"] != "unexplored" for ref in selected):
        raise ValueError("Only distinct unexplored candidates may be selected")
    rows, registrations = decision_table.interface_candidate_rows(table_id, profile,
                                            [by_id[ref] for ref in selected])
    if set(obligation_mapping) - set(registrations.values()):
        raise ValueError("Obligation mapping names an unregistered combination")
    mapped_items = [dict(by_id[ref], status="registered", combinationRef=row)
                    for ref, row in registrations.items()]
    coverage = coverage_report.map_interface_candidates_to_obligations(
        mapped_items, obligation_mapping, set(known_obligations))
    refreshed = exploration.explore(channels, profile, snapshot=snapshot, registrations=registrations,
                    known_combinations=set(registrations.values()), obligations=known_obligations,
                    obligation_map=coverage["obligationMap"], not_applicable=not_applicable,
                    pair_clauses=pair_clauses)
    for row in rows:
        row["obligationRefs"] = coverage["obligationMap"].get(row["candidateId"], [])
    return dict(rows=rows, exploration=refreshed, coverage=coverage["counts"],
                obligationDetails=coverage["rows"], approved=False, executionEvidence=False)

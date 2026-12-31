"""Scoped memory exploration registration and obligation projection (docs/42 §9.3)."""
from sael.analysis.memory_exploration import explore_memory, summarize, port_pair_targets
from sael.combination.interaction_cases import register_memory_candidates
from sael.combination.decision_table import memory_candidate_rows
from sael.verification.coverage_report import map_memory_cells_to_obligations


def preview_memory(spec, *, snapshot_id, profile_id, table_id, known_obligation_ids, ledger=None,
                   pair_offset=0, pair_limit=500):
    if not isinstance(spec, dict) or not all(isinstance(s, str) and s for s in
                                           (snapshot_id, profile_id, table_id)):
        return dict(status="unknown", reason="SCOPE_UNDEFINED")
    if (spec.get("snapshot"), spec.get("profile")) != (snapshot_id, profile_id):
        return dict(status="stale", reason="SCOPE_MISMATCH")
    cells = explore_memory(spec, ledger)
    registration = register_memory_candidates(cells, profile_id, snapshot_id)
    # Generate only candidates admitted by the registration gate.
    allowed = {r["id"] for r in registration["registered"]}
    rows, ids = memory_candidate_rows(table_id, profile_id, [c for c in cells if c["id"] in allowed])
    mapping = map_memory_cells_to_obligations(cells, ids, set(known_obligation_ids))
    pairs = port_pair_targets(spec, limit=pair_limit, offset=pair_offset, ledger=ledger)
    pair_registration = register_memory_candidates(pairs['targets'], profile_id, snapshot_id)
    pair_allowed = {r['id'] for r in pair_registration['registered']}
    pair_rows, pair_ids = memory_candidate_rows(table_id, profile_id,
        [c for c in pairs['targets'] if c['id'] in pair_allowed])
    pair_mapping = map_memory_cells_to_obligations(pairs['targets'], pair_ids, set(known_obligation_ids))
    return dict(status="candidate", snapshotId=snapshot_id, profileId=profile_id,
                summary=summarize(cells), cells=cells, registration=registration,
                rows=rows, mapping=mapping, portPairs=pairs, pairRegistration=pair_registration,
                pairRows=pair_rows, pairMapping=pair_mapping, verified=False)

"""Populate the M2 derived index from canonical snapshot records."""
import json
from functools import lru_cache
from combination_identity import identity_key, interaction_canonical

KINDS = ("DecisionTable", "OperationDefinition", "InteractionCase", "ExplorationPlan",
         "GapRecord", "GapAction", "DomainDefinition", "ResourceDefinition",
         "ObservableDefinition", "CaseAssessment")


def populate(db, snapshot, cancel=None):
    marks = ",".join("?" for _ in KINDS)
    db.execute(f"""INSERT INTO comb_record(snapshot_id,entity_id,kind,revision,content_digest,json)
        SELECT snapshot_id,entity_id,kind,revision,content_digest,json FROM record
        WHERE snapshot_id=? AND kind IN ({marks})""", (snapshot, *KINDS))
    db.execute("""INSERT INTO comb_table(snapshot_id,table_id)
        SELECT snapshot_id,entity_id FROM comb_record WHERE snapshot_id=? AND kind='DecisionTable'""", (snapshot,))
    db.execute("""INSERT INTO comb_operation(snapshot_id,operation_id)
        SELECT snapshot_id,entity_id FROM comb_record WHERE snapshot_id=? AND kind='OperationDefinition'""", (snapshot,))
    @lru_cache(maxsize=4096)
    def lookup(kind, key):
        row = db.execute("SELECT json FROM comb_record WHERE snapshot_id=? AND entity_id=? AND kind=?",
                         (snapshot, key, kind)).fetchone()
        return json.loads(row[0]) if row else None
    for key, raw in db.execute("""SELECT entity_id,json FROM comb_record
            WHERE snapshot_id=? AND kind='InteractionCase' ORDER BY entity_id""", (snapshot,)):
        if cancel and cancel():
            raise InterruptedError("combination index canceled")
        case = json.loads(raw)
        # Canonicalization accepts record collections, not ID dictionaries.
        # Restrict each collection to this case's references to avoid scanning
        # the entire catalog for every indexed case.
        case_operations = [value for key in sorted({o['operationId'] for o in case['occurrences']})
                           if (value := lookup('OperationDefinition', key)) is not None]
        case_resources = [value for key in sorted({b['resourceRef'] for b in case['resourceBindings']})
                          if (value := lookup('ResourceDefinition', key)) is not None]
        semantic = identity_key(interaction_canonical(case, case_operations, case_resources), interaction=True)
        db.execute("INSERT INTO comb_interaction(snapshot_id,case_id,semantic_key) VALUES(?,?,?)",
                   (snapshot, key, semantic))
        occurrences = {o["id"]: o for o in case["occurrences"]}
        operation_by_id = {op['id']: op for op in case_operations if op['profileId'] == case['profileId']}
        steps = {step['id']: step for step in case['steps']}
        def valid_occurrence(occurrence):
            operation = operation_by_id.get(occurrence['operationId'])
            step = steps.get(occurrence['stepRef'])
            if not operation or not step or step['domainRef'] != case['domainRef']:
                return False
            phases = [phase for phase in operation['phases'] if phase['id'] == occurrence['phaseId']]
            return len(phases) == 1 and phases[0]['domainRef'] == step['domainRef']
        resolved = {oid: o for oid, o in occurrences.items() if valid_occurrence(o)}
        db.executemany("""INSERT INTO comb_occurrence(snapshot_id,case_id,occurrence_id,operation_id,phase_id)
            VALUES(?,?,?,?,?)""", ((snapshot, key, o["id"], o["operationId"], o["phaseId"])
                                   for o in resolved.values()))
        pairs = set()
        for relation in case["relations"]:
            ends = [occurrences[relation[k]] for k in ("from", "to")]
            if any(e['id'] not in resolved for e in ends):
                continue
            a, b = (e["operationId"] for e in ends)
            if relation["kind"] == "same_edge":
                a, b = sorted((a, b))
            pairs.add((relation["kind"], a, b))
        db.executemany("INSERT INTO comb_pair VALUES(?,?,?,?,?)",
                       ((snapshot, key, kind, a, b) for kind, a, b in sorted(pairs)))
    db.execute("""INSERT INTO comb_gap(snapshot_id,gap_id,review_state,disposition,json)
        SELECT snapshot_id,entity_id,'candidate','open',json FROM comb_record
        WHERE snapshot_id=? AND kind='GapRecord'""", (snapshot,))

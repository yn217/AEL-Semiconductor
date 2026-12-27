"""Scoped register-field projection over the existing CSR candidate contract."""
from copy import deepcopy
from sael.core.semiconductor_model import validate_register_map, reset_bits


def register_field_projection(records, snapshot, profile, anchor_ids):
    diagnostics = validate_register_map(records, snapshot, profile, anchor_ids=anchor_ids)
    if diagnostics:
        return dict(status="unknown", diagnostics=diagnostics, fields=[])
    fields = []
    for record in records:
        if record["kind"] == "Field":
            fields.append(dict(id=record["id"], resetBitsLsbFirst=reset_bits(record),
                               sourceAnchors=deepcopy(record["sourceAnchors"]),
                               swReadPolicy=record["swReadPolicy"], swWritePolicy=record["swWritePolicy"],
                               hwEffects=deepcopy(record["hwEffects"]),
                               updateRules=deepcopy(record["updateRules"])))
    return dict(status="candidate", diagnostics=[], fields=fields)

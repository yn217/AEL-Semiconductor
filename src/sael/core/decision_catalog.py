"""Semantic validation for structured M2 decision-table candidates.

The catalog is explicit input. Validation grants no approval or execution
status, and domain constraints remain descriptive in M2.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from combination_catalog import component_available, literal_fits
from decision_table import DecisionTablePreview


@lru_cache(maxsize=1)
def table_validator():
    schema = json.loads((RESOURCE_ROOT / "contracts/schemas/combination-record-candidate.schema.json").read_text("utf8"))
    return Draft202012Validator({"$ref": "#/$defs/decisionTable", "$defs": schema["$defs"]})


def validate_table(model, catalog, table):
    if not table_validator().is_valid(table):
        return ["invalid_schema"]
    if (table["profileId"], table["baseSnapshotId"]) != (model.profile, model.snapshot_id):
        return ["snapshot_or_profile"]
    issues = set()
    if not component_available(model, table["componentRef"]):
        issues.add("unresolved_component")

    def anchors(refs):
        if any(ref not in model.resolved or model.records.get(ref, {}).get("kind") != "Anchor" for ref in refs):
            issues.add("unresolved_anchor")

    anchors(table["sourceAnchorRefs"])
    for group in ("axes", "outputs", "rules", "domainConstraints"):
        ids = [item["id"] for item in table[group]]
        if len(set(ids)) != len(ids):
            issues.add("duplicate_" + group)
    output_observables = {}
    for group in ("axes", "outputs"):
        for item in table[group]:
            anchors(item["sourceAnchorRefs"])
            obs = catalog.observable(item["observable"], item["domainRef"], item["phase"])
            if not obs:
                issues.add("unresolved_" + group)
            elif group == "outputs":
                output_observables[item["id"]] = obs
            if group == "axes":
                partitions = item["partitions"]
                if len({p["id"] for p in partitions}) != len(partitions):
                    issues.add("duplicate_partition")
                for partition in partitions:
                    anchors(partition["sourceAnchorRefs"])
    for constraint in table["domainConstraints"]:
        anchors(constraint["sourceAnchorRefs"])
    for rule in table["rules"]:
        anchors(rule["sourceAnchorRefs"])
        anchors(rule["priorityAnchorRefs"])
        for output, expectation in rule["expectations"].items():
            anchors(expectation["sourceAnchorRefs"])
            obs = output_observables.get(output)
            if obs and expectation["kind"] == "literal" and not literal_fits(expectation["value"], obs["valueType"]):
                issues.add("invalid_expectation_value")
    # The same selector and local-ID checks power bounded preview enumeration.
    try:
        DecisionTablePreview(table)
    except ValueError as error:
        issues.add("invalid_selector_or_id")
    return sorted(issues)


def candidate_page(table, start, size):
    """Page an already validated table without treating its rules as reviewed."""
    preview = DecisionTablePreview(table)
    if (type(start) is not int or not 0 <= start <= preview.total or type(size) is not int
            or not 1 <= size <= 100 or size * len(preview.outputs) > 2000):
        raise ValueError("Table page exceeds bounds")
    rows, byte_count = [], 0
    for ordinal in range(start, min(preview.total, start + size)):
        row = preview.page(ordinal, 1)["rows"][0]
        encoded_size = len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf8"))
        if byte_count + encoded_size > 4 * 1024 * 1024:
            if not rows:
                raise ValueError("Table row exceeds page byte limit")
            break
        rows.append(row)
        byte_count += encoded_size
    end = start + len(rows)
    return dict(tableId=table["id"], candidateOnly=True, total=str(preview.total), start=str(start),
                rows=rows, next=str(end) if end < preview.total else None,
                status="preview", constraintsEvaluated=False)

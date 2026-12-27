"""Validate the manual M2 catalog candidate against a pinned Core snapshot.

Catalog entries are supplied explicitly. This module never derives signal,
clock or resource identities from RTL. Invalid entries cannot resolve refs.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = RESOURCE_ROOT / "contracts/schemas/combination-record-candidate.schema.json"
KINDS = {"DomainDefinition": "domain", "ResourceDefinition": "resource",
         "ObservableDefinition": "observable", "OperationDefinition": "operation"}


@lru_cache(maxsize=1)
def validators():
    schema = json.loads(SCHEMA.read_text("utf8"))
    return {kind: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for kind, name in KINDS.items()}

@lru_cache(maxsize=1)
def interaction_validator():
    schema = json.loads(SCHEMA.read_text("utf8"))
    return Draft202012Validator({"$ref": "#/$defs/interaction", "$defs": schema["$defs"]})


def decimal_compare(left, right):
    """Compare schema-validated decimal strings without a machine-size limit."""
    negative_left, negative_right = left.startswith("-"), right.startswith("-")
    if negative_left != negative_right:
        return -1 if negative_left else 1
    a, b = left.lstrip("-"), right.lstrip("-")
    order = ((len(a), a) > (len(b), b)) - ((len(a), a) < (len(b), b))
    return -order if negative_left else order


def literal_fits(value, spec):
    kind = spec["kind"]
    if value["type"] != kind or kind == "unknown":
        return False
    raw = value["value"]
    if kind == "integer":
        return ((spec["minimum"] is None or decimal_compare(raw, spec["minimum"]) >= 0)
                and (spec["maximum"] is None or decimal_compare(raw, spec["maximum"]) <= 0))
    if kind == "bits":
        return len(raw) == spec["width"] and (spec["logicStates"] == 4 or not set(raw) & set("xz"))
    return True


def location_key(location):
    return (location["componentRef"], tuple(location["instancePath"]), location["symbol"])

def component_available(model, key):
    component = model.records.get(key, {})
    return (component.get("kind") == "Component" and component.get("lifecycle") != "deprecated"
            and model.profile in component.get("profiles", []))


class CombinationCatalog:
    def __init__(self, model, entries):
        self.records, self.errors, self.locations = {}, {}, {}
        counts = {}
        for record in entries:
            key = record.get("id") if isinstance(record, dict) else None
            if not isinstance(key, str):
                raise ValueError("Catalog record requires a string ID")
            counts[key] = counts.get(key, 0) + 1
            self.records[key] = record
        for key, record in self.records.items():
            kind = record.get("kind")
            if counts[key] != 1:
                self.errors[key] = "duplicate_id"
            elif kind not in KINDS:
                self.errors[key] = "unknown_kind"
            elif not validators()[kind].is_valid(record):
                self.errors[key] = "invalid_schema"
            elif record["profileId"] != model.profile or record["baseSnapshotId"] != model.snapshot_id:
                self.errors[key] = "snapshot_or_profile"
            elif any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
                     for a in record["sourceAnchorRefs"]):
                self.errors[key] = "unresolved_anchor"
            else:
                component = record.get("componentRef", record.get("location", {}).get("componentRef"))
                if not component_available(model, component):
                    self.errors[key] = "unresolved_component"

        # A location must resolve uniquely in the current catalog.
        locations = {}
        for key, record in self.records.items():
            if key not in self.errors and record["kind"] == "ObservableDefinition":
                locations.setdefault(location_key(record["location"]), []).append(key)
        for keys in locations.values():
            if len(keys) > 1:
                for key in keys:
                    self.errors[key] = "ambiguous_location"

        def available(key, kind):
            return key not in self.errors and self.records.get(key, {}).get("kind") == kind

        # Propagate invalid dependencies until stable, including clock/observable
        # cycles. Valid cycles are allowed when every referenced entry resolves.
        changed = True
        while changed:
            changed = False
            for key, record in self.records.items():
                if key in self.errors:
                    continue
                kind, error = record["kind"], None
                if kind == "DomainDefinition":
                    clocks = locations.get(location_key(record["clock"]), [])
                    if record["resetRefs"]:
                        error = "unresolved_reset_catalog"
                    elif (len(clocks) != 1 or not available(clocks[0], "ObservableDefinition")
                          or self.records[clocks[0]]["role"] == "abstract_state"):
                        error = "unresolved_clock"
                    elif self.records[clocks[0]]["domainRef"] not in (None, key):
                        error = "clock_domain_mismatch"
                elif kind in ("ResourceDefinition", "ObservableDefinition"):
                    domain = record["domainRef"]
                    if domain is not None and not available(domain, "DomainDefinition"):
                        error = "unresolved_domain"
                    if kind == "ResourceDefinition":
                        axes = record["identityAxes"]
                        if len({a["id"] for a in axes}) != len(axes):
                            error = "duplicate_axis"
                        elif any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
                                 for axis in axes for a in axis["sourceAnchorRefs"]):
                            error = "unresolved_axis_anchor"
                    elif record["valueType"]["kind"] == "integer":
                        spec = record["valueType"]
                        if (spec["minimum"] is not None and spec["maximum"] is not None
                                and decimal_compare(spec["minimum"], spec["maximum"]) > 0):
                            error = "invalid_integer_range"
                elif kind == "OperationDefinition":
                    phases = record["phases"]
                    if len({p["id"] for p in phases}) != len(phases):
                        error = "duplicate_phase"
                    elif any(not available(p["domainRef"], "DomainDefinition") for p in phases):
                        error = "unresolved_domain"
                    elif any(not available(r, "ResourceDefinition") for r in record["resourceRefs"]):
                        error = "unresolved_resource"
                    elif any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
                             for phase in phases for a in phase["sourceAnchorRefs"]):
                        error = "unresolved_phase_anchor"
                if error:
                    self.errors[key] = error
                    changed = True
        self.locations = {loc: keys[0] for loc, keys in locations.items()
                          if len(keys) == 1 and keys[0] not in self.errors}

    def get(self, key, kind):
        record = self.records.get(key)
        return record if key not in self.errors and record and record["kind"] == kind else None

    def observable(self, location, domain, phase):
        key = self.locations.get(location_key(location))
        record = self.get(key, "ObservableDefinition")
        if not record or record["domainRef"] != domain or phase not in record["allowedPhases"]:
            return None
        return record

    def interaction_identity(self, model, record):
        """Resolve a structured candidate; return a key only after reference checks."""
        from combination_identity import identity_key, interaction_canonical
        from interaction_cases import validate_interaction

        if not interaction_validator().is_valid(record):
            return None, ["invalid_schema"]
        if record["profileId"] != model.profile or record["baseSnapshotId"] != model.snapshot_id:
            return None, ["snapshot_or_profile"]
        if not component_available(model, record["componentRef"]):
            return None, ["unresolved_component"]
        issues = []
        def check_anchors(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key == "sourceAnchorRefs":
                        if any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
                               for a in child):
                            issues.append("unresolved_anchor")
                    elif key == "obligationRefs":
                        if any(model.records.get(a, {}).get("kind") != "VerificationObligation"
                               or model.records[a].get("profileId") != model.profile for a in child):
                            issues.append("unresolved_obligation")
                    else:
                        check_anchors(child)
            elif isinstance(value, list):
                for child in value:
                    check_anchors(child)
        check_anchors(record)
        domain = record["domainRef"]
        if not self.get(domain, "DomainDefinition"):
            issues.append("unresolved_domain")
        # Only referenced definitions participate in this case. Scanning the
        # entire catalog per case makes batch review quadratic in catalog size.
        operation_ids = {item['operationId'] for item in record['occurrences']}
        resource_ids = {item['resourceRef'] for item in record['resourceBindings']}
        operations = {key: value for key in operation_ids
                      if (value := self.get(key, 'OperationDefinition')) is not None}
        resources = {key: value for key in resource_ids
                     if (value := self.get(key, 'ResourceDefinition')) is not None}
        try:
            validate_interaction(record, operations)
            bindings = {b["label"]: b for b in record["resourceBindings"]}
            if len(bindings) != len(record["resourceBindings"]):
                issues.append("duplicate_binding")
            for binding in bindings.values():
                resource = resources.get(binding["resourceRef"])
                axes = resource and resource["identityAxes"]
                if (not resource or resource["domainRef"] != domain or resource["profileId"] != model.profile
                        or set(binding["coordinates"]) != {a["id"] for a in axes}
                        or any(binding["coordinates"][a["id"]] not in a["values"] for a in axes)):
                    issues.append("unresolved_binding")
            for relation in record["resourceRelations"]:
                left = bindings.get(relation["leftLabel"])
                right = bindings.get(relation["rightLabel"])
                if not left or not right:
                    issues.append("unresolved_binding")
                    continue
                same = (left["resourceRef"], left["coordinates"]) == (right["resourceRef"], right["coordinates"])
                if relation["kind"] == "unknown":
                    issues.append("unresolved_resource_relation")
                elif same != (relation["kind"] == "same"):
                    issues.append("resource_identity_conflict")
            for occurrence in record["occurrences"]:
                op = operations[occurrence["operationId"]]
                if any(label not in bindings or bindings[label]["resourceRef"] not in op["resourceRefs"]
                       for label in occurrence["resourceLabels"]):
                    issues.append("operation_resource_mismatch")
            for condition in record["initialConditions"]:
                if not self.observable(condition["observable"], domain, condition["phase"]):
                    issues.append("unresolved_condition")
            for step in record["steps"]:
                for stimulus in step["stimuli"]:
                    obs = self.observable(stimulus["observable"], step["domainRef"], stimulus["phase"])
                    if not obs or obs["role"] != "input" or not literal_fits(stimulus["value"], obs["valueType"]):
                        issues.append("invalid_stimulus")
            observations = {}
            for expectation in record["expectations"]:
                obs = self.observable(expectation["observable"], domain, expectation["phase"])
                expected = expectation["expectation"]
                if not obs or (expected["kind"] == "literal" and not literal_fits(expected["value"], obs["valueType"])):
                    issues.append("invalid_observation")
                elif expected["kind"] == "literal":
                    # A step denotes one domain edge. Distinct expectation IDs
                    # cannot make contradictory literals at that point compatible.
                    point = (expectation["stepRef"], expectation["phase"], obs["id"])
                    value = expected["value"]
                    if point in observations and observations[point] != value:
                        issues.append("conflicting_observation")
                    observations[point] = value
        except (KeyError, ValueError, TypeError):
            issues.append("invalid_interaction_references")
        if issues:
            return None, sorted(set(issues))
        serialized = interaction_canonical(record, list(operations.values()), list(resources.values()))
        return identity_key(serialized, interaction=True), ([] if serialized else ["manual_duplicate_review"])


def check_bundle(model, bundle):
    """Read-only candidate report. Duplicate keys are reported without merging."""
    if (not isinstance(bundle, dict) or not {"catalog", "cases"} <= set(bundle)
            or set(bundle) - {"catalog", "cases", "tables"}
            or not isinstance(bundle["catalog"], list) or not isinstance(bundle["cases"], list)
            or not isinstance(bundle.get("tables", []), list) or not (bundle["cases"] or bundle.get("tables"))):
        raise ValueError("Expected catalog and nonempty cases or tables arrays")
    catalog = CombinationCatalog(model, bundle["catalog"])
    results, groups, ids = [], {}, set()
    for record in bundle["cases"]:
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ValueError("Each case requires a string ID")
        if record["id"] in ids or record["id"] in catalog.records:
            raise ValueError("Duplicate candidate ID")
        ids.add(record["id"])
        key, issues = catalog.interaction_identity(model, record)
        results.append(dict(id=record["id"], semanticKey=key, issues=issues))
        if key:
            groups.setdefault(key, []).append(record["id"])
    report = dict(snapshotId=model.snapshot_id, profileId=model.profile, catalogErrors=catalog.errors,
                  cases=results, duplicateCandidates=[sorted(ids) for ids in groups.values() if len(ids) > 1],
                  approval="not_reviewed")
    if "tables" in bundle:
        from decision_catalog import validate_table
        from decision_table import DecisionTablePreview
        used = ids | set(catalog.records)
        tables = []
        for table in bundle["tables"]:
            if not isinstance(table, dict) or not isinstance(table.get("id"), str) or table["id"] in used:
                raise ValueError("Invalid or duplicate table ID")
            used.add(table["id"])
            issues = validate_table(model, catalog, table)
            tables.append(dict(id=table["id"], issues=issues,
                               caseCount=None if issues else str(DecisionTablePreview(table).total),
                               approval="not_reviewed"))
        report["tables"] = tables
    return report

"""Reference checks for canonical M2 records. These checks do not approve behavior."""
from interaction_cases import validate_interaction


def check_record(model, record):
    rid = record["id"]

    def reference(target, kind):
        obj = model.ref(rid, target, kind)
        if obj and obj.get("lifecycle") == "deprecated":
            model.report("REF-001", rid, "Deprecated reference: " + target)
            return None
        if obj and "profileId" in obj and obj["profileId"] != record["profileId"]:
            model.report("REF-001", rid, "Incompatible profile: " + target)
            return None
        return obj

    def anchors(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "sourceAnchorRefs":
                    for anchor in item:
                        model.ref(rid, anchor, "Anchor")
                else:
                    anchors(item)
        elif isinstance(value, list):
            for item in value:
                anchors(item)

    anchors(record)
    if record["profileId"] not in model.profiles:
        model.report("REF-001", rid, "Unknown profile: " + record["profileId"])
    component_refs = [record["componentRef"]] if "componentRef" in record else []
    if record["kind"] == "DomainDefinition":
        component_refs.append(record["clock"]["componentRef"])
    if record["kind"] == "InteractionCase":
        component_refs.extend(item["observable"]["componentRef"] for item in
                              record["initialConditions"] + record["expectations"])
        component_refs.extend(stimulus["observable"]["componentRef"] for step in record["steps"]
                              for stimulus in step["stimuli"])
    for component_id in dict.fromkeys(component_refs):
        component = model.ref(rid, component_id, "Component")
        if component and (component.get("lifecycle") == "deprecated" or
                          record["profileId"] not in component.get("profiles", [])):
            model.report("REF-001", rid, "Component unavailable for profile: " + component_id)
    kind = record["kind"]
    if kind == "DomainDefinition":
        return
    if kind == "ResourceDefinition":
        reference(record["domainRef"], "DomainDefinition")
        ids = [axis["id"] for axis in record["identityAxes"]]
        if len(ids) != len(set(ids)):
            model.report("ID-001", rid, "Duplicate resource identity axis")
    elif kind == "OperationDefinition":
        ids = [phase["id"] for phase in record["phases"]]
        if len(ids) != len(set(ids)):
            model.report("ID-001", rid, "Duplicate operation phase")
        for phase in record["phases"]:
            reference(phase["domainRef"], "DomainDefinition")
        for ref in record["resourceRefs"]:
            reference(ref, "ResourceDefinition")
    elif kind == "InteractionCase":
        reference(record["domainRef"], "DomainDefinition")
        for step in record["steps"]:
            reference(step["domainRef"], "DomainDefinition")
        for relation in record["relations"]:
            reference(relation["domainRef"], "DomainDefinition")
        for condition in record["initialConditions"]:
            reference(condition["domainRef"], "DomainDefinition")
        bindings = {b["label"]: b["resourceRef"] for b in record["resourceBindings"]}
        for binding in record["resourceBindings"]:
            resource = reference(binding["resourceRef"], "ResourceDefinition")
            if resource:
                axes = {a["id"]: set(a["values"]) for a in resource["identityAxes"]}
                coordinates = binding["coordinates"]
                if set(coordinates) != set(axes) or any(value not in axes.get(axis, ())
                                                         for axis, value in coordinates.items()):
                    model.report("REF-001", rid, "Invalid or incomplete resource coordinates: " + binding["label"])
        for expectation in record["expectations"]:
            for ref in expectation["obligationRefs"]:
                reference(ref, "VerificationObligation")
        operations = {}
        for occurrence in record["occurrences"]:
            op = reference(occurrence["operationId"], "OperationDefinition")
            if op:
                operations[op["id"]] = op
                for label in occurrence["resourceLabels"]:
                    if label in bindings and bindings[label] not in op["resourceRefs"]:
                        model.report("REF-001", rid, "Resource not declared by operation: " + label)
        try:
            validate_interaction(record, operations)
        except ValueError as exc:
            model.report("REF-001", rid, str(exc))

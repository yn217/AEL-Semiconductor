"""Re-evaluate supported canonical gap targets without trusting client evidence."""
from sael.source.model_loader import digest
from sael.combination.canonical_combination_read import specification_anchors, table
from sael.analysis.gap_review import GapConflict


def evaluate_registered(model, gap):
    """Return a snapshot-bound digest and whether the targeted diagnostic remains.

    Missing targets or unsupported kinds cannot establish resolution.
    """
    kind = gap.get("gapKind")
    if kind not in ("missing_expected", "evidence_unconfirmed", "conflict", "conflicting_rules"):
        raise GapConflict("No evaluator for this gap kind")
    cases = {}
    selected = []
    cells = {}
    for target in gap["targets"]:
        if target["kind"] == "decision_cell":
            key = target["tableRef"]
            if key not in cells:
                result = table(model, key)
                if result is None or key not in model.resolved:
                    raise GapConflict("Current decision table unavailable")
                cells[key] = result
            try:
                cell = cells[key][1].cell_at(target["selections"], target["outputId"])
            except ValueError:
                raise GapConflict("Current decision cell unavailable") from None
            selected.append((None, cell))
            continue
        if target["kind"] != "interaction_expectation":
            raise GapConflict("No evaluator for this target")
        key = target["caseRef"]
        case = model.records.get(key)
        if (key not in model.resolved or not case or case.get("kind") != "InteractionCase"
                or case.get("profileId") != model.profile or case.get("lifecycle") == "deprecated"):
            raise GapConflict("Current interaction case unavailable")
        matches = [e for e in case["expectations"] if e["id"] == target["expectationId"]]
        if len(matches) != 1:
            raise GapConflict("Current expectation unavailable")
        cases[key] = case
        selected.append((key, matches[0]))
    present = False
    for key, item in selected:
        if key is None:
            # A proposed or ungrounded value cannot clear a specification gap.
            present |= item["specificationState"] != "defined"
            if kind in ("conflict", "conflicting_rules"):
                present |= item["candidateConflict"]
            continue
        value = item["expectation"]
        if kind == "missing_expected":
            present |= value["kind"] in ("undefined", "unknown")
        elif kind == "evidence_unconfirmed":
            refs = value["sourceAnchorRefs"]
            present |= (value["kind"] == "unknown" or not refs
                        or len(specification_anchors(model, refs)) != len(refs))
        else:
            point = (item["stepRef"], item["phase"], digest(item["observable"]))
            literals = {digest(other["expectation"]["value"]) for other in cases[key]["expectations"]
                        if other["expectation"]["kind"] == "literal"
                        and (other["stepRef"], other["phase"], digest(other["observable"])) == point}
            present |= value["kind"] != "literal" or len(literals) > 1
    generations = {key: result[2] for key, result in cells.items()}
    evidence = digest([model.snapshot_id, model.profile, digest(gap), cases, generations, bool(present)])
    return evidence, bool(present)

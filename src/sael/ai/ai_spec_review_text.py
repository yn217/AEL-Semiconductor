"""Conservative, deterministic review of explicit FIFO boundary rules.

Only the supplied specification is examined. Unrecognized wording remains
unresolved and never becomes an approved requirement.
"""
import re


def review_fifo_text(text, *, complete=True):
    if not isinstance(text, str):
        raise TypeError("specification must be text")
    if not isinstance(complete, bool):
        raise TypeError("complete must be a boolean")
    lines = text.splitlines()
    scope = {"kind": "provided_specification", "lineCount": len(lines), "complete": complete}
    # SR-04 explicitly covers simultaneous events and priority in docs/26.
    # Auxiliary procedures remain unknown until their rule set is adopted.
    base = {"targetKey": "FIFO-FULL-SIMULTANEOUS", "ruleId": "SR-04",
            "affectedRefs": ["FIFO-FULL-SIMULTANEOUS"], "searchScope": scope,
            "missingUnits": [] if complete else ["unretrieved specification units"],
            "alternativeInterpretations": [], "proposedDisposition": "human_review"}
    if not re.search(r"fifo", text, re.I):
        return [dict(base, classification="incomplete_search", sourceAnchorRefs=[],
                     determination="unknown",
                     rationale="FIFO の記述がないため、この規則の判定対象外です。")]
    anchors = [{"line": i, "text": line.strip()}
               for i, line in enumerate(lines, 1) if line.strip()]
    decisions = []
    for anchor in anchors:
        line = anchor["text"].lower()
        if not re.search(r"full|満杯", line):
            continue
        if not re.search(r"read", line) or not re.search(r"write", line):
            continue
        if not re.search(r"同時|simultaneous|concurrent", line):
            continue
        # Match explicit priority or acceptance pairs. A mention alone is
        # insufficient to establish either decision.
        def priority(operation):
            match = re.search(
                rf"{operation}\s*(を)?\s*優先(?:する(?!とは限らない)|とする|し(?!ない)|[。。、, .]|$)"
                rf"|\bprioriti[sz]e\s+{operation}\b(?!\s+(?:never|not))", line)
            return bool(match and not re.search(r"(?:not|never|don't)\s+$", line[:match.start()]))
        read_wins = priority("read")
        write_wins = priority("write")
        read_reject = bool(re.search(r"read\s*(は|を)?\s*(受理しない|拒否|抑止)", line))
        write_reject = bool(re.search(r"write\s*(は|を)?\s*(受理しない|拒否|抑止)", line))
        if read_wins or (write_reject and re.search(r"read\s*(は|を)?\s*(受理する|許可|受け付け)", line)):
            decisions.append(("read", anchor))
        if write_wins or (read_reject and re.search(r"write\s*(は|を)?\s*(受理する|許可|受け付け)", line)):
            decisions.append(("write", anchor))
    if not complete:
        return [dict(base, classification="incomplete_search", sourceAnchorRefs=[],
                     rationale="仕様書全体を取得できていません。")]
    by_priority = {p for p, _ in decisions}
    if len(by_priority) > 1:
        refs = list({a["line"]: a for _, a in decisions}.values())
        return [dict(base, classification="conflict_candidate", sourceAnchorRefs=refs,
                     rationale="Full時の同時Read/Writeに異なる優先規則があります。",
                     counterexample={"precondition": "FIFO full", "action": "read and write",
                                     "timing": "same cycle", "expectedDifference": "read vs write priority",
                                     "basis": "source lines " + ",".join(str(a["line"]) for a in refs)})]
    if by_priority:
        return []
    # A general rule may resolve the boundary. Leave it for human review
    # instead of claiming a missing rule from a narrow phrase match.
    general = [a for a in anchors if re.search(r"常に|すべて|全て|always|all cases", a["text"], re.I)
               and re.search(r"read|write", a["text"], re.I)
               and re.search(r"優先|prioriti[sz]|受理|accept|reject", a["text"], re.I)]
    relevant = [a for a in anchors if re.search(r"full|満杯", a["text"], re.I)]
    relevant = relevant or [a for a in anchors if re.search(r"read|write", a["text"], re.I)]
    return [dict(base, classification="ambiguous" if general else "missing_candidate",
                 sourceAnchorRefs=general or relevant or anchors[:1],
                 rationale="Full時の同時Read/Writeの優先規則を明示的に確認できません。")]

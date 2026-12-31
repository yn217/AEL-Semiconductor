"""SYS-92-04 evidence projection for a fixed, independently specified fixture."""
from copy import deepcopy
import json
from pathlib import Path

FIXTURE = dict(tops=["top"], defines={}, parameters={}, includeDirs=[], includes=[],
               sources=[dict(id="A1", path="a.sv", text=(
                   "module leaf #(parameter WIDTH=1); endmodule\n"
                   "module top; leaf #(.WIDTH(8)) u8(); leaf #(.WIDTH(16)) u16(); endmodule\n"))])
# Written from the SV fixture and ELAB-D01, independently of frontend output.
ORACLE = {"widths": {"top.u8": "8", "top.u16": "16"}, "definitionCount": 1}


def verdict(data, result, oracle):
    import elaboration
    if not isinstance(result, dict) or not isinstance(result.get("executionEvidence"), dict):
        return "not_run"
    evidence = result["executionEvidence"]
    if not evidence.get("inputDigest") or not evidence.get("outputDigest"):
        return "not_run"
    if (evidence["inputDigest"] != elaboration.config_digest(data)
            or evidence["outputDigest"] != elaboration.normalized_digest(result)
            or evidence.get("status") != result.get("status")):
        return "invalid_evidence"
    if result.get("status") != "elaborated":
        return "fail"
    rows = {r["path"]: r for r in result.get("items", [])}
    if any(path not in rows for path in oracle["widths"]):
        return "fail"
    widths = {path: rows[path].get("parameters", {}).get("WIDTH") for path in oracle["widths"]}
    definitions = {rows[path].get("definitionRef") for path in oracle["widths"]}
    if None in definitions or widths != oracle["widths"] or len(definitions) != oracle["definitionCount"]:
        return "fail"
    return "pass"


def make_record():
    import elaboration
    data, oracle = deepcopy(FIXTURE), deepcopy(ORACLE)
    result = elaboration.compile_profile(data)
    return dict(fixture=data, oracle=oracle, result=result, verdict=verdict(data, result, oracle),
                reproduction="python tools/elab92_acceptance_evidence.py --output <new-file>")


def compare_platform_records(left, right):
    """ELAB-D10 requires two actual OS runs of the same fixture and parser version."""
    import elaboration
    if {r.get("os") for r in (left, right)} != {"Windows", "Linux"}:
        return "not_run"
    for record in (left, right):
        if record.get("fixture") != FIXTURE or record.get("oracle") != ORACLE:
            return "invalid_evidence"
        if verdict(record["fixture"], record.get("result"), record["oracle"]) != "pass":
            return "invalid_evidence"
        if not (record.get("result") or {}).get("parserVersion"):
            return "not_run"
    a, b = left["result"], right["result"]
    if a["parserVersion"] != b["parserVersion"]:
        return "incomparable_parser_versions"
    return "pass" if elaboration.normalized_digest(a) == elaboration.normalized_digest(b) else "fail"


def save_record(path, record):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")

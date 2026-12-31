"""Check declared checker observation bindings before fixed-trace assessment."""
from sael.analysis import checker_assessment as assessment

SIGNALS = ("rst_n", "wr_en", "rd_en", "wr_accept", "rd_accept", "occupancy")
LOCATION = ("signal", "lsb", "width", "phase", "clock", "instance")
CONTEXT = ("snapshotId", "profileId", "instance", "clock", "reset", "enable", "bounds")


def assess_observations(case, checker, specification, binding):
    """Compare explicit observation declarations, then run the existing control.

    Binding declarations do not prove the checker actually uses those signals.
    Negative controls remain necessary. No checker approval is produced.
    """
    problems = []
    if not all(isinstance(x, dict) for x in (case, specification, binding)):
        return dict(status="inconclusive", reasons=["missing assessment inputs"], approvable=False)
    for field in CONTEXT:
        expected, actual = specification.get(field), binding.get(field)
        if expected is None or expected == "" or actual is None or actual != expected:
            problems.append("context mismatch or missing: " + field)
    for field in CONTEXT:
        if case.get(field) != specification.get(field):
            problems.append("case scope differs: " + field)
    anchors = specification.get("sourceAnchorRefs")
    if (not isinstance(anchors, list) or not anchors or
            any(not isinstance(ref, str) or not ref.strip() for ref in anchors) or
            not specification.get("oracleRef")):
        problems.append("specification source or oracle missing")
    if (case.get("oracleRef") != specification.get("oracleRef") or
            specification.get("oracleDigest") != assessment.ORACLE_DIGEST):
        problems.append("oracle reference or digest differs")
    if (not specification.get("oracleApprovalRef") or
            case.get("oracleApprovalRef") != specification.get("oracleApprovalRef") or
            case.get("oracleApproved") is not True):
        problems.append("oracle approval reference missing or differs")
    if case.get("terminated") is not True:
        problems.append("execution termination unconfirmed")
    if (not binding.get("checkerRef") or binding.get("checkerRef") != case.get("checkerRef") or
            binding.get("checkerDigest") != assessment._digest(checker) or
            case.get("recordedCheckerDigest") != binding.get("checkerDigest")):
        problems.append("checker reference or digest differs")
    expected_map, actual_map = specification.get("observations"), binding.get("observations")
    if not isinstance(expected_map, dict) or not isinstance(actual_map, dict):
        problems.append("observation map missing")
    else:
        for signal in SIGNALS:
            expected, actual = expected_map.get(signal), actual_map.get(signal)
            if not isinstance(expected, dict) or not isinstance(actual, dict):
                problems.append("observation missing: " + signal)
                continue
            if (any(not isinstance(expected.get(k), str) or not expected[k].strip()
                    for k in ("signal", "phase", "clock", "instance")) or
                    type(expected.get("lsb")) is not int or expected["lsb"] < 0 or
                    type(expected.get("width")) is not int or expected["width"] < 1 or
                    expected.get("clock") != specification.get("clock") or
                    expected.get("instance") != specification.get("instance")):
                problems.append("observation specification invalid: " + signal)
                continue
            for field in LOCATION:
                if type(actual.get(field)) is not type(expected[field]) or actual.get(field) != expected[field]:
                    problems.append("observation differs: " + signal + "." + field)
    if not isinstance(case.get("rows"), list) or any(
            not isinstance(row, dict) or "rst_n" not in row for row in case.get("rows", [])):
        problems.append("reset observation missing")
    if problems:
        return dict(status="inconclusive", reasons=problems, approvable=False)
    result = assessment.assess(case, checker)
    return dict(result, observationBinding="declared_fields_match", approvable=False)

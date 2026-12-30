"""Version-pinned source-link inspection for the L2 MSHR evaluation fixture."""
import re

from sael.verification.async_fifo_workbench import _source, receipt_bytes
from sael.verification.source_inspection import inspect_links, manifest

PATTERNS = {
    "REQ-MSHR-001": ("VP-MSHR-01", "VP-MSHR-04"),
    "REQ-MSHR-002": ("VP-MSHR-01",),
    "REQ-MSHR-003": ("VP-MSHR-02", "VP-MSHR-03", "VP-MSHR-09"),
    "REQ-MSHR-004": ("VP-MSHR-05",),
    "REQ-MSHR-005": ("VP-MSHR-07",),
    "REQ-MSHR-006": ("VP-MSHR-06", "VP-MSHR-08", "VP-MSHR-09"),
    "REQ-MSHR-007": ("VP-MSHR-10",),
}


def _compact_sv(text):
    # Structural checks are deliberately limited to the evaluation RTL idioms.
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    return re.sub(r"\s+", "", text)


def _fixture_checks(sources):
    req, table, resp = (sources[key] for key in ("ART-RTL-REQ", "ART-RTL-TBL", "ART-RTL-RESP"))

    def has(source, expression):
        return _compact_sv(expression) in source

    req, table, resp = map(_compact_sv, (req, table, resp))
    return {
        "FX-05": {
            "full_line_lookup": has(req, "st[e] != 2'd0 && line[e] == req_line"),
            "pre_free_allocation": has(req, "wire can_alloc = !hit && free_any;")
                and has(req, "if (st[e] == 2'd0)"),
            "initial_waiter": has(table, "if (alloc && req_entry == E_W'(e))")
                and has(table, "line[e] <= req_line;") and has(table, "waiter[e][0] <= req_id;"),
            "merge_waiter": has(table, "if (merge && req_entry == E_W'(e))")
                and has(table, "nwait[e] <= nwait[e] + C_W'(1);")
                and has(table, "waiter[e][nwait[e][$clog2(WAITERS)-1:0]] <= req_id;"),
            "last_response_free": has(resp, "assign free = resp_hs && last;")
                and has(table, "if (free && free_entry == E_W'(e)) st[e] <= 2'd0;"),
        },
        "FX-06": {
            "merge_with_waiter_space": has(req, "wire can_merge = hit && st[hit_entry] == 2'd1 && nwait[hit_entry] < C_W'(WAITERS);"),
            "merge_independent_of_free": has(req, "assign merge = req_valid && req_ready && can_merge;")
                and has(req, "assign req_ready = rst_n && (can_merge || can_alloc);"),
            "allocation_excludes_hits": has(req, "wire can_alloc = !hit && free_any;"),
            "refill_and_merge_updates": has(table, "if (merge && req_entry == E_W'(e))")
                and bool(re.search(r"(?<!else)if\(refill&&refill_entry==E_W'\(e\)\)begin", table))
                and has(table, "data[e] <= refill_data;"),
        },
    }


def inspect_mshr(model):
    required = {key: ("implemented_by", "verified_by") if key in
                ("REQ-MSHR-004", "REQ-MSHR-005", "REQ-MSHR-007") else ("implemented_by",)
                for key in PATTERNS}
    receipt = inspect_links(model, PATTERNS, required)
    # The linked artifacts are checked in full because the transition and the
    # waiter update occupy different source ranges. The receipt retains the
    # resolved links and input hashes from inspect_links.
    targets = {link["targetId"] for row in receipt["rows"] for link in row["links"]}
    artifacts = ("ART-RTL-REQ", "ART-RTL-TBL", "ART-RTL-RESP")
    if not set(artifacts) <= targets:
        raise ValueError("Missing linked MSHR structural artifacts")
    sources = {key: "\n".join(_source(model, key)) for key in artifacts}
    checks = _fixture_checks(sources)
    receipt["fixtureChecks"] = {
        fx: {"checks": values, "status": "pass" if all(values.values()) else "fail",
             "scope": "evaluation RTL structure only"}
        for fx, values in checks.items()
    }
    # Preserve the individual requirement paths, including missing SVA links.
    # A structural inspection cannot establish a simulation PASS.
    rows = {row["requirementId"]: row for row in receipt["rows"]}
    case_requirements = {
        "FX-05": ("REQ-MSHR-002", "REQ-MSHR-003", "REQ-MSHR-005"),
        "FX-06": ("REQ-MSHR-003", "REQ-MSHR-006"),
    }
    receipt["caseTraceability"] = {}
    for case, requirements in case_requirements.items():
        paths = []
        for rid in requirements:
            row = rows[rid]
            targets = {link["targetId"] for link in row["links"]}
            paths.append(dict(requirementId=rid, patternIds=row["patternIds"],
                              rtlArtifacts=sorted(t for t in targets if t.startswith("ART-RTL-")),
                              svaLinked="ART-SVA" in targets))
        receipt["caseTraceability"][case] = dict(paths=paths, executionStatus="not_run")
    return receipt


def evidence_manifest(model, receipt, artifact_id, run_id, started_at, ended_at):
    return manifest(model, receipt, inspect_mshr, artifact_id, run_id, started_at, ended_at,
                    "L2 MSHR source inspection", "l2-mshr-source-inspection")


def main():
    import argparse
    import sys
    import model_loader
    parser = argparse.ArgumentParser(description="Inspect linked L2 MSHR sources")
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    sys.stdout.buffer.write(receipt_bytes(inspect_mshr(model_loader.load(args.project, args.profile))))


if __name__ == "__main__":
    main()

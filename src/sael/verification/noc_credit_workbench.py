"""NoC credit Workbench inspection receipts (REM-050 / FX-07 and FX-08).

Source inspection is separate from simulation. A registered receipt can be
imported as inconclusive checkpoint evidence through the standard importer.
"""
import hashlib
import re

import evidence
from sael.server.api_read import View
from sael.verification.async_fifo_workbench import _source, _span, receipt_bytes

SMOKE_COUNTS = {"01": "reset_mid", "02": "exhaust", "03": "zero_return", "04": "same_vc",
                "05": "cross_vc", "06": "hold_contest", "07": "owner_wait", "08": "tail_stall",
                "09": "next_after_tail", "10": "single_contest", "11": "violations"}


def smoke_checks(output, returncode):
    """Extract only complete, successful directed smoke observations."""
    summaries = re.findall(r'^SUMMARY (.+)$', output, re.M)
    if returncode != 0 or len(summaries) != 1 or 'PASS' not in output.splitlines():
        raise ValueError('No successful NoC smoke execution')
    pairs = re.findall(r'(\w+)=(\d+)', summaries[0])
    counts = {key: int(value) for key, value in pairs}
    if len(counts) != len(pairs) or counts.get('errors') != 0 or counts.get('violations') != 1:
        raise ValueError('Invalid NoC smoke summary')
    if any(counts.get(name, 0) < 1 for name in SMOKE_COUNTS.values()):
        raise ValueError('Incomplete NoC smoke coverage')
    return [('VP-NOC-' + number, 'CP-01', 'PASS') for number in SMOKE_COUNTS]


def inspect_noc(model):
    """Inspect the current profile's linked RTL/SVA ranges and pattern records."""
    # Progress is conditional and has no standalone implementation artifact. Keep
    # that open diagnostic visible while inspecting the independent credit/owner
    # traces. Other blocking diagnostics invalidate this inspection.
    blocking = [d for d in model.diagnostics if d["blocking"] and not (
        d["ruleId"] == "TRC-001" and d["entityId"] == "REQ-NOC-007"
        and d["message"] == "Missing implemented_by")]
    if model.profile != "default" or model.fatal or blocking:
        raise ValueError("A valid default-profile snapshot is required")
    inputs = evidence.input_digests(model)
    view = View(model)
    rows = []
    try:
        for fx, reqs in (
            ("FX-07", {"REQ-NOC-002": ("VP-NOC-03", "VP-NOC-04", "VP-NOC-05")}),
            ("FX-08", {"REQ-NOC-004": ("VP-NOC-07", "VP-NOC-08"),
                       "REQ-NOC-005": ("VP-NOC-08", "VP-NOC-09")}),
        ):
            links, paths, fragments = [], [], {"implemented_by": [], "verified_by": []}
            for req, patterns in reqs.items():
                if req not in view.records:
                    raise ValueError("Missing requirement: " + req)
                local = []
                for trace in view.outgoing.get(req, []):
                    link = view._link(trace, False, [])
                    if link["relation"] not in fragments:
                        continue
                    if link["resolutionState"] != "resolved":
                        raise ValueError("Unresolved trace: " + link["id"])
                    local.append(link)
                    for span in link["spans"]:
                        if "span" in span:
                            fragments[link["relation"]].append(
                                _span(_source(model, span["artifactId"]), span["span"]))
                for pattern in patterns:
                    if not any(l["targetId"] == pattern for l in local):
                        raise ValueError("Missing pattern trace: " + pattern)
                rtl_links = [l for l in local if l["relation"] == "implemented_by"
                             and l["targetId"].startswith("ART-RTL-")
                             and any("span" in s for s in l["spans"])]
                sva_links = [l for l in local if l["relation"] == "verified_by"
                             and l["targetId"] == "ART-SVA-NOC"
                             and any("span" in s for s in l["spans"])]
                if not rtl_links or not sva_links:
                    raise ValueError("Missing anchored RTL or SVA trace: " + req)
                paths.append(dict(requirementId=req, patternIds=list(patterns),
                                  rtlTraceIds=[l["id"] for l in rtl_links],
                                  svaTraceIds=[l["id"] for l in sva_links]))
                links.extend(local)
            rtl = "\n".join(fragments["implemented_by"])
            sva = "\n".join(fragments["verified_by"])
            if fx == "FX-07":
                checks = {
                    "decrement": "credit <= credit - 1'b1" in rtl,
                    "increment": "credit <= credit + 1'b1" in rtl,
                    "per_vc_return": ".returned(credit_return[v])" in rtl,
                    "ledger_assertion": "credit[v] == ledger[v]" in sva,
                }
            else:
                checks = {
                    "owner_selected": "owner_valid ? owner_src : arb_src" in rtl,
                    "owner_set": "owner_valid <= 1'b1" in rtl,
                    "tail_release": "accept_type == 2'd2" in rtl and "owner_valid <= 1'b0" in rtl,
                    "owner_hold_assertion": "a_owner_keep:" in sva,
                    "release_assertion": "a_release:" in sva and "$past(accept" in sva,
                }
            rows.append(dict(id=fx, requirements=list(reqs), paths=paths,
                             executionStatus="not_run", patterns=sorted({p for ps in reqs.values() for p in ps}),
                             checks=checks, links=[dict(id=l["id"], targetId=l["targetId"], spans=l["spans"])
                                                   for l in links],
                             status="pass" if all(checks.values()) else "fail",
                             scope="structural inspection only"))
    finally:
        view.db.close()
    return dict(profileId=model.profile, inputIdentity=hashlib.sha256(receipt_bytes(inputs)).hexdigest(),
                inputs=inputs, rows=rows,
                limitations=["No simulation or SVA execution", "Progress requires environment assumptions"])


def evidence_manifest(model, receipt, artifact_id, run_id, started_at, ended_at):
    """Bind a registered byte-identical inspection log to the current input digests."""
    current = inspect_noc(model)
    if receipt_bytes(current) != receipt_bytes(receipt):
        raise ValueError("Receipt does not match current inspected inputs")
    artifact, source = model.records.get(artifact_id, {}), model.sources.get(artifact_id)
    digest = hashlib.sha256(receipt_bytes(receipt)).hexdigest()
    if (artifact.get("artifactKind") != "log" or source is None or artifact_id in model.stale
            or source.hash != digest or model.profile not in artifact.get("profiles", [])):
        raise ValueError("Register the exact receipt bytes as a current profile log first")
    patterns = sorted({p for row in current["rows"] for p in row["patterns"]})
    return dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + run_id, runId=run_id, revision=1,
                title="NoC credit structural inspection", owner="fixture", lifecycle="draft",
                profileId=model.profile, tool=dict(name="noc-credit-structural", version="1"), seed=None,
                startedAt=started_at, endedAt=ended_at, provenance="real", artifacts=[artifact_id],
                inputs=dict(current["inputs"], commandDigest=hashlib.sha256(b"[]").hexdigest()),
                results=[dict(patternId=p, checkpointId="CP-01", artifactId=artifact_id, status="inconclusive",
                              reason="Source structure inspected; behavioral simulation and progress not executed")
                         for p in patterns])


def main():
    import argparse
    import sys
    import model_loader
    parser = argparse.ArgumentParser(description="Inspect linked NoC credit sources")
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    sys.stdout.buffer.write(receipt_bytes(inspect_noc(model_loader.load(args.project, args.profile))))


if __name__ == "__main__":
    main()

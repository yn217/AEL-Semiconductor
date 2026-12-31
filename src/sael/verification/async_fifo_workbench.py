"""Async FIFO workbench inspection receipts for REM-036 / FX-01 and FX-02.

Checks are structural and limited to the linked source ranges. They do not
establish physical CDC safety or simulation results. Publish receipts through
the existing EvidenceRun importer after registering the receipt as a log.
"""
import hashlib
import json
import re

import evidence
from sael.server.api_read import View

_LIMIT = 1024 * 1024


def _source(model, artifact):
    source = model.sources.get(artifact)
    if source is None or artifact in model.stale or source.stamp[2] > _LIMIT:
        raise ValueError("Missing, stale or oversized source: " + artifact)
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(_LIMIT + 1)
        source.check(stream)
    if len(raw) > _LIMIT or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError("Changed source: " + artifact)
    return raw.decode("utf8").split("\n")


def _span(lines, span):
    a, b = span["startLine"] - 1, span["endLine"] - 1
    if not 0 <= a <= b < len(lines):
        raise ValueError("Invalid source range")
    part = lines[a:b + 1]
    part[-1] = part[-1][:span["endColumn"] - 1]
    part[0] = part[0][span["startColumn"] - 1:]
    return "\n".join(part)


def _compact(text):
    return re.sub(r"\s+", "", text)


def _flag_checks(rtl, sva):
    rtl, sva = _compact(rtl), _compact(sva)
    return {
        "full_write_domain": _compact("assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], "
                                      "wq2_rgray[PTR_W-3:0]});") in rtl,
        "empty_read_domain": _compact("assign empty = (rgray == rq2_wgray);") in rtl,
        "full_write_edge": _compact("a_full_flag: assert property (@(posedge wclk) "
            "disable iff (!w_ready) full == (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], "
            "wq2_rgray[PTR_W-3:0]})") in sva,
        "empty_read_edge": _compact("a_empty_flag: assert property (@(posedge rclk) "
            "disable iff (!r_ready) empty == (rgray == rq2_wgray)") in sva,
    }


def _sync_structure(text):
    """Conservative structural check of the two first-stage fanouts."""
    clean = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    clean = "\n".join(line.split("//", 1)[0] for line in clean.splitlines())
    lines = [line.strip() for line in clean.splitlines()]
    allowed = {
        "wq1_rgray": ("logic [PTR_W-1:0] wq1_rgray, wq2_rgray;", "wq1_rgray <= '0;",
                       "wq1_rgray <= rgray;", "wq2_rgray <= wq1_rgray;"),
        "rq1_wgray": ("logic [PTR_W-1:0] rq1_wgray, rq2_wgray;", "rq1_wgray <= '0;",
                       "rq1_wgray <= wgray;", "rq2_wgray <= rq1_wgray;"),
    }
    def clocked_block(first, second, clock, reset):
        pattern = r"\balways_ff\s*@\s*\(([^)]*)\)\s*begin\b"
        matches = []
        for match in re.finditer(pattern, clean):
            depth, end = 1, None
            for token in re.finditer(r"\b(begin|end)\b", clean[match.end():]):
                depth += 1 if token.group(1) == "begin" else -1
                if depth == 0:
                    end = match.end() + token.start()
                    break
            if end is None:
                continue
            body = clean[match.end():end]
            if re.search(r"\b" + first + r"\s*<=", body):
                sensitivity = re.sub(r"\s+", " ", match.group(1).strip())
                matches.append(sensitivity == f"posedge {clock} or negedge {reset}"
                               and f"if (!{reset})" in body
                               and bool(re.search(r"\b" + second + r"\s*<=\s*" + first + r"\s*;", body)))
        return matches == [True]

    return (all(all(line in allowed[name] for line in lines if re.search(r"\b" + name + r"\b", line))
                and all(lines.count(line) == 1 for line in allowed[name]) for name in allowed)
            and clocked_block("wq1_rgray", "wq2_rgray", "wclk", "w_ready")
            and clocked_block("rq1_wgray", "rq2_wgray", "rclk", "r_ready"))


def inspect_fifo(model):
    """Inspect the selected profile's real trace links and source, never inferred evidence."""
    if model.profile != "default" or model.fatal or any(
            d["blocking"] for d in model.diagnostics):
        raise ValueError("A valid default-profile snapshot is required")
    inputs = evidence.input_digests(model)
    view = View(model)
    rows = []
    try:
        for fx, req, patterns in (("FX-01", "REQ-AF-003", ("VP-AF-07", "VP-AF-08")),
                                  ("FX-02", "REQ-AF-004", ("VP-AF-01", "VP-AF-02"))):
            if req not in view.records:
                raise ValueError("Missing requirement: " + req)
            links, fragments = [], {"implemented_by": [], "verified_by": []}
            for trace in view.outgoing.get(req, []):
                link = view._link(trace, False, [])
                if link["relation"] not in fragments:
                    continue
                links.append(link)
                if link["resolutionState"] != "resolved":
                    raise ValueError("Unresolved trace: " + link["id"])
                for span in link["spans"]:
                    if "span" in span:
                        expected = "rtl" if link["relation"] == "implemented_by" else "sva"
                        artifact = model.records.get(span["artifactId"], {})
                        if (link["targetId"] != span["artifactId"]
                                or artifact.get("artifactKind") != expected):
                            raise ValueError("Trace span belongs to a different artifact: " + link["id"])
                        fragments[link["relation"]].append(_span(_source(model, span["artifactId"]), span["span"]))
            for pattern in patterns:
                if not any(l["targetId"] == pattern for l in links):
                    raise ValueError("Missing pattern trace: " + pattern)
            rtl = "\n".join(fragments["implemented_by"])
            sva = "\n".join(fragments["verified_by"])
            if fx == "FX-01":
                whole_rtl = "\n".join(_source(model, "ART-RTL"))
                structure = _sync_structure(whole_rtl)
                mutations = (
                    whole_rtl.replace("wq2_rgray <= wq1_rgray;", "wq2_rgray <= rgray;"),
                    whole_rtl.replace("assign full = (wgray == {~wq2_rgray", "assign full = (wgray == {~wq1_rgray"),
                    whole_rtl.replace("rq2_wgray <= rq1_wgray;", "rq2_wgray <= wgray;"),
                    whole_rtl.replace("assign empty = (rgray == rq2_wgray);", "assign empty = (rgray == rq1_wgray);"),
                )
                checks = {
                    "first_stage_fanout": structure,
                    "fault_controls_detected": all(m != whole_rtl and not _sync_structure(m) for m in mutations),
                    "read_to_write_stages": "wq1_rgray <= rgray;" in rtl and "wq2_rgray <= wq1_rgray;" in rtl,
                    "write_to_read_stages": "rq1_wgray <= wgray;" in rtl and "rq2_wgray <= rq1_wgray;" in rtl,
                    "write_clock_property": bool(re.search(r"a_read_sync:[^;]*@\(posedge wclk\)[^;]*wq2_rgray == \$past\(wq1_rgray\)", sva, re.S)),
                    "read_clock_property": bool(re.search(r"a_write_sync:[^;]*@\(posedge rclk\)[^;]*rq2_wgray == \$past\(rq1_wgray\)", sva, re.S)),
                }
            else:
                checks = _flag_checks(rtl, sva)
            rows.append(dict(id=fx, requirementId=req, patternIds=list(patterns), checks=checks,
                             status="pass" if all(checks.values()) else "fail",
                             links=[dict(id=l["id"], targetId=l["targetId"], spans=l["spans"]) for l in links],
                             scope="structural inspection only"))
    finally:
        view.db.close()
    # Log artifacts and evidence records do not participate in input_digests.
    # This identity remains stable when the receipt itself is registered.
    identity = hashlib.sha256(receipt_bytes(inputs)).hexdigest()
    return dict(inputIdentity=identity, profileId=model.profile, inputs=inputs, rows=rows,
                limitations=["No physical CDC signoff", "No simulation or timing measurement"])


def receipt_bytes(receipt):
    return json.dumps(receipt, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf8")


def evidence_manifest(model, receipt, artifact_id, run_id, started_at, ended_at):
    """Create an importable inspection run for a registered, byte-identical receipt log.

    VP-AF-07 reports the structural checks. The two behavioral scenarios
    remain inconclusive until separately executed. Physical CDC is not assessed.
    """
    current = inspect_fifo(model)
    if receipt_bytes(current) != receipt_bytes(receipt):
        raise ValueError("Receipt does not match current inspected inputs")
    artifact, source = model.records.get(artifact_id, {}), model.sources.get(artifact_id)
    digest = hashlib.sha256(receipt_bytes(receipt)).hexdigest()
    if (artifact.get("artifactKind") != "log" or source is None or artifact_id in model.stale
            or source.hash != digest or model.profile not in artifact.get("profiles", [])):
        raise ValueError("Register the exact receipt bytes as a current profile log first")
    row = current["rows"][0]
    return dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + run_id, runId=run_id, revision=1,
                title="Async FIFO structural inspection", owner="fixture", lifecycle="draft",
                profileId=model.profile, tool=dict(name="async-fifo-structural", version="1"), seed=None,
                startedAt=started_at, endedAt=ended_at, provenance="real", artifacts=[artifact_id],
                inputs=dict(current["inputs"], commandDigest=hashlib.sha256(b"[]").hexdigest()),
                results=[dict(patternId="VP-AF-07", checkpointId="CP-01", artifactId=artifact_id,
                              status=row["status"], reason="Linked source structural checks; physical CDC not assessed"),
                         *[dict(patternId=pattern, checkpointId="CP-01", artifactId=artifact_id,
                                status="inconclusive", reason="Domain-specific structure inspected; simulation not run")
                           for pattern in ("VP-AF-01", "VP-AF-02")]])


def main():
    import argparse
    import sys
    import model_loader
    parser = argparse.ArgumentParser(description="Inspect linked async FIFO sources")
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    sys.stdout.buffer.write(receipt_bytes(inspect_fifo(model)))


if __name__ == "__main__":
    main()

"""Version-pinned structural inspection for the AXI write arbiter fixture.

Inspection never runs a simulator or establishes protocol compliance.
"""
from sael.verification.async_fifo_workbench import receipt_bytes
from sael.verification.source_inspection import inspect_links, manifest


PATTERNS = {
    "REQ-AWA-001": ("VP-AWA-01",),
    "REQ-AWA-002": ("VP-AWA-02",),
    "REQ-AWA-003": ("VP-AWA-03", "VP-AWA-04"),
    "REQ-AWA-004": ("VP-AWA-05", "VP-AWA-09", "VP-AWA-10"),
    "REQ-AWA-005": ("VP-AWA-06", "VP-AWA-07"),
    "REQ-AWA-006": ("VP-AWA-07",),
    "REQ-AWA-007": ("VP-AWA-08",),
}


def inspect_arbiter(model):
    return inspect_links(model, PATTERNS, {key: ("implemented_by", "verified_by") for key in PATTERNS})


def evidence_manifest(model, receipt, artifact_id, run_id, started_at, ended_at):
    return manifest(model, receipt, inspect_arbiter, artifact_id, run_id, started_at, ended_at,
                    "AXI write arbiter source inspection", "axi-arbiter-source-inspection")


def main():
    import argparse
    import sys
    import model_loader
    parser = argparse.ArgumentParser(description="Inspect linked AXI arbiter sources")
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    sys.stdout.buffer.write(receipt_bytes(inspect_arbiter(model_loader.load(args.project, args.profile))))


if __name__ == "__main__":
    main()

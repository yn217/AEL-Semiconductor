"""Version-pinned source-link inspection for the L2 MSHR evaluation fixture."""
from sael.verification.async_fifo_workbench import receipt_bytes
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


def inspect_mshr(model):
    required = {key: ("implemented_by", "verified_by") if key in
                ("REQ-MSHR-004", "REQ-MSHR-005", "REQ-MSHR-007") else ("implemented_by",)
                for key in PATTERNS}
    return inspect_links(model, PATTERNS, required)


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

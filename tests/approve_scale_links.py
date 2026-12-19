"""Approve every Trace of a generated scale project through the production review code.

The generator's traces are unapproved candidates, so measurements that follow links
automatically (approved Follow) must not reuse an explicit click on a candidate (REM-031, C24).
Reviews are written with reviews._review so digests, profile digest and history are real.
The project must be a generated one; this refuses anything else. Output: JSON count to stdout.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews


def approve_all(project, limit=None):
    project = Path(project)
    if not (project / "specs" / "scale.md").is_file() or not (project / "rtl" / "scale.sv").is_file():
        raise ValueError("Not a generated scale project")
    model = model_loader.load(project)
    if model.fatal:
        raise ValueError("Project does not load")
    folder = project / ".sael" / "reviews"
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for record in list(model.by_kind["Trace"]):
        if not record["id"].startswith("TR-SCALE-"):
            continue
        if limit is not None and count >= limit:
            break
        body = dict(targetId=record["id"], targetDigest=model.target_digest(record["id"]),
                    decision="approved", reason="C24 scale measurement: generated link approved by script")
        review = reviews._review(model, body)
        (folder / (review["id"] + ".json")).write_text(
            json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    print(json.dumps({"approved": approve_all(args.project, args.limit)}))

"""Add synthetic review records to a generated SCALE-BENCH fixture only."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import reviews


def add_reviews(project, count):
    project = Path(project).resolve()
    config = model_loader.read_object(project / "sael.project.yaml")
    if config.get("projectId") != "SCALE-BENCH" or config.get("title") != "Synthetic scale benchmark":
        raise ValueError("Only generated synthetic scale projects are supported")
    destination = project / ".sael/reviews"
    if destination.exists() or count < 1:
        raise ValueError("Reviews already exist or count is invalid")
    model = model_loader.load(project, allow_bundles=True)
    if model.fatal:
        raise ValueError("Invalid synthetic project")
    targets = sorted((r for r in model.by_kind["Trace"]
                      if r["id"].startswith("TR-SCALE-") and r["id"].endswith("-0")),
                     key=lambda r: r["id"])
    if count > len(targets):
        raise ValueError("Requested more synthetic reviews than available targets")
    with TemporaryDirectory(dir=project) as temporary:
        stage = Path(temporary) / "reviews"
        stage.mkdir()
        with patch.object(reviews.getpass, "getuser", return_value="SYNTHETIC-BENCHMARK"):
            for start in range(0, count, 128):
                records = []
                for trace in targets[start:min(start + 128, count)]:
                    key = trace["id"]
                    records.append(reviews._review(model, dict(targetId=key,
                        targetDigest=model.target_digest(key), decision="approved",
                        reason="Synthetic benchmark fixture only")))
                (stage / f"BUNDLE-{start:06d}.json").write_text(
                    json.dumps(dict(schemaVersion=1, records=records), separators=(",", ":")) + "\n",
                    encoding="utf8")
        stage.rename(destination)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--count", type=int, required=True)
    args = parser.parse_args()
    print(f"Synthetic reviews written: {add_reviews(args.project, args.count)}")

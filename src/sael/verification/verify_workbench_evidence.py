"""Verify Workbench capture files and their source fingerprint without approving review."""

from sael.project.resources import RESOURCE_ROOT
import argparse
import hashlib
import json
from pathlib import Path
import re

SCREENS = frozenset({"spec-rtl", "multiple-links", "spec-pattern", "spec-sva", "rtl-sva",
                     "swapped", "navigation-collapsed", "matrix"})


def verify(directory, expected_fingerprint=None):
    root = Path(directory).resolve()
    manifest = json.loads((root / "capture.json").read_text("utf8"))
    if not re.fullmatch(r"[a-f0-9]{64}", manifest.get("sourceFingerprint", "")):
        raise ValueError("Invalid source fingerprint")
    if expected_fingerprint is not None and manifest["sourceFingerprint"] != expected_fingerprint:
        raise ValueError("Capture belongs to a different source tree")
    if not re.fullmatch(r"[a-f0-9]{64}", manifest.get("snapshotId", "")):
        raise ValueError("Invalid snapshot ID")

    def check_file(name, digest, magic):
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Evidence path is unavailable or outside capture directory")
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            first = stream.read(8)
            if not first.startswith(magic):
                raise ValueError("Unexpected evidence file type: " + name)
            sha.update(first)
            while chunk := stream.read(1024 * 1024):
                sha.update(chunk)
        if sha.hexdigest() != digest:
            raise ValueError("Evidence digest mismatch: " + name)

    if "taskCard" in manifest or "independentEvaluation" in manifest:
        if manifest.get("independentEvaluation") is not False:
            raise ValueError("Automated capture cannot count as independent evaluation")
        card = manifest["taskCard"]
        if Path(card["path"]).is_absolute() or ".." in Path(card["path"]).parts:
            raise ValueError("Task card path must be repository-relative")
        card_path = RESOURCE_ROOT / card["path"]
        if not card_path.is_file() or hashlib.sha256(card_path.read_bytes()).hexdigest() != card["sha256"]:
            raise ValueError("Task card digest mismatch")

    expected = {f"{theme}-{screen}.png" for theme in ("dark", "light") for screen in SCREENS}
    events = manifest["events"]
    if len(events) != len(expected) or {event["screen"] for event in events} != expected:
        raise ValueError("Missing or duplicate screen captures")
    for event in events:
        if not event["screen"].startswith(event["theme"] + "-"):
            raise ValueError("Screen theme mismatch")
        check_file(event["screen"], event["sha256"], b"\x89PNG\r\n\x1a\n")
    if (set(manifest["videos"]) != {"dark", "light"}
            or len({v["path"] for v in manifest["videos"].values()}) != 2):
        raise ValueError("Missing theme recordings")
    for video in manifest["videos"].values():
        check_file(video["path"], video["sha256"], b"\x1a\x45\xdf\xa3")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--historical", action="store_true", help="Verify files without requiring the current source tree")
    args = parser.parse_args()
    from acceptance_audit import evidence_fingerprint
    try:
        verify(args.directory, None if args.historical else evidence_fingerprint())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Evidence verification failed: {exc}\n")
    print("Capture files verified; independent review remains separate.")


if __name__ == "__main__":
    main()

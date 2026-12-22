"""Create an isolated, non-overwriting multi-file comparison fixture for browser checks."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
REQ = "REQ-FIFO-001"
EXTRA = 130


def create_project(destination):
    destination = Path(destination)
    shutil.copytree(ROOT / "examples/sync_fifo", destination, ignore=shutil.ignore_patterns(".sael-cache"))
    lines = ["module extra;"]
    for n in range(EXTRA):
        lines += [f"  wire r{n:03d};", ""]
    lines.append("endmodule")
    data = "\n".join(lines).encode()
    (destination / "rtl/extra.sv").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    base = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fixture")

    def write(folder, record):
        (destination / ".sael" / folder / (record["id"] + ".json")).write_text(json.dumps(record), "utf8")

    write("artifacts", dict(base, id="ART-EXTRA", title="rtl/extra.sv", kind="Artifact", artifactKind="rtl",
                            path="rtl/extra.sv", contentHash=digest, profiles=["default"]))
    refs = []
    for n in range(EXTRA):
        key = f"ANC-EXTRA-{n:03d}"
        text = f"wire r{n:03d};"
        line = 2 + 2 * n
        write("anchors", dict(base, id=key, title=key, kind="Anchor", artifact="ART-EXTRA", anchorKind="range",
                              locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
                              snapshot=dict(contentHash=digest, span=dict(startLine=line, startColumn=3,
                                                                         endLine=line, endColumn=3 + len(text)))))
        refs.append(dict(anchorId=key, role="implementation", order=n))
    write("traces", dict(base, id="TR-EXTRA", title="TR-EXTRA", kind="Trace", **{"from": {"id": REQ}, "to": {"id": "ART-EXTRA"}},
                         relation="implemented_by", anchors=refs, role="implementation", rationale="fixture",
                         scope=["default"], origin="manual"))
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new directory; must not already exist")
    create_project(parser.parse_args().destination)

"""Generate an isolated, deterministic performance project. Output must not exist."""
import argparse
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/sync_fifo"


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def generate(output, requirements=10_000, rtl_lines=1_000_000, short_lines=10_000, seed=42, bundle_size=0,
             benchmark_reviews=False, benchmark_review_count=32, realistic=False, spec_lines_count=None,
             benchmark_all_links=False):
    if requirements < 1 or rtl_lines < requirements * 5 + 2 or short_lines < 2 or not 0 <= bundle_size <= 10000:
        raise ValueError("RTL needs five lines per requirement plus module boundaries")
    if type(benchmark_review_count) is not int or benchmark_review_count < 1:
        raise ValueError("benchmark_review_count must be positive")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    for folder in ("specs", "rtl", "verif", ".sael/artifacts", ".sael/requirements",
                   ".sael/anchors", ".sael/traces"):
        (output / folder).mkdir(parents=True, exist_ok=True)

    buffers, sizes, sequence = defaultdict(list), defaultdict(int), defaultdict(int)
    def flush(folder):
        if not buffers[folder]:
            return
        path = output / ".sael" / folder / f"BUNDLE-{sequence[folder]:06d}.json"
        path.write_bytes(b'{"schemaVersion":1,"records":[' + b",".join(buffers[folder]) + b"]}\n")
        buffers[folder].clear()
        sizes[folder] = 0
        sequence[folder] += 1

    def save(folder, record):
        raw = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf8")
        if not bundle_size:
            (output / ".sael" / folder / (record["id"] + ".json")).write_bytes(raw + b"\n")
            return
        if len(raw) > 4 * 1024**2 - 64:
            raise ValueError("Record exceeds bundle limit")
        if len(buffers[folder]) >= bundle_size or sizes[folder] + len(raw) + 64 > 4 * 1024**2:
            flush(folder)
        buffers[folder].append(raw)
        sizes[folder] += len(raw) + 1

    def template(path):
        return json.loads((FIXTURE / ".sael" / path).read_text(encoding="utf8"))

    config = {
        "schemaVersion": 1, "projectId": "SCALE-BENCH", "title": "Synthetic scale benchmark",
        "roots": {"specs": ["specs"], "rtl": ["rtl"], "verif": ["verif"], "sidecar": ".sael"},
        "ignore": [".sael-cache/**"], "defaultProfile": "default",
        "profiles": [{"id": "default", "topModules": ["scale"], "orderedSources": ["rtl/scale.sv"],
                      "includeDirs": [], "defines": {}, "parameterOverrides": {},
                      "languageMode": "systemverilog", "toolMode": "generic"}],
    }
    (output / "sael.project.yaml").write_text(json.dumps(config, indent=2) + "\n", encoding="utf8")
    spec_lines = [f"Signals sig_{i * 5:06d} through sig_{i * 5 + 4:06d} shall follow clk."
                  for i in range(requirements)]
    if spec_lines_count is not None:
        if spec_lines_count < requirements:
            raise ValueError("spec_lines_count must cover requirements")
        for i in range(requirements, spec_lines_count):
            section, part = divmod(i - requirements, 6)
            spec_lines.append((
                f"## Interface group {section:06d}",
                "The controller samples requests on the rising edge of clk.",
                "| Condition | Expected behavior |",
                "| --- | --- |",
                "| Reset asserted | Clear the valid flag |",
                f"| Request {section:06d} accepted | Update the response register |",
            )[part])
    spec_text = "\n".join(spec_lines) + "\n"
    (output / "specs/scale.md").write_bytes(spec_text.encode("utf8"))
    spec_hash = digest(spec_text)
    order = list(range(requirements * 5))
    random.Random(seed).shuffle(order)
    positions = {signal: line for line, signal in enumerate(order)}
    rtl_hash = hashlib.sha256()
    rtl_path = output / "rtl/scale.sv"
    with rtl_path.open("wb") as stream:
        def write(text):
            raw = text.encode("utf8")
            stream.write(raw)
            rtl_hash.update(raw)
        write("module scale(input logic clk);\n")
        for i in order:
            write(f"wire sig_{i:06d} = clk;\n")
        remaining = rtl_lines - requirements * 5 - 2
        if realistic:
            lane = 0
            while remaining >= 6:
                write(f"logic [7:0] count_{lane:07d};\n")
                write(f"always_ff @(posedge clk) begin : lane_{lane:07d}\n")
                write(f"  if (count_{lane:07d} == 8'hff) begin // wrap counter\n")
                write(f"    count_{lane:07d} <= '0;\n")
                write("  end\n")
                write("end\n")
                remaining -= 6
                lane += 1
            for _ in range(remaining):
                write("// end of generated lane group\n")
        else:
            block = b"// padding\n" * 10000
            while remaining:
                n = min(remaining, 10000)
                raw = block[:n * len(b"// padding\n")]
                stream.write(raw)
                rtl_hash.update(raw)
                remaining -= n
        write("endmodule\n")
    short = ("module scale_short;\n" + "// padding\n" * (short_lines - 2) + "endmodule\n").encode()
    (output / "rtl/short.sv").write_bytes(short)
    rtl_hash = rtl_hash.hexdigest()
    artifact = template("artifacts/ART-RTL.json")
    for aid, path, content_hash, kind in (
        ("ART-SCALE-RTL", "rtl/scale.sv", rtl_hash, "rtl"),
        ("ART-SCALE-SHORT", "rtl/short.sv", hashlib.sha256(short).hexdigest(), "rtl"),
        ("ART-SCALE-SPEC", "specs/scale.md", spec_hash, "spec"),
    ):
        save("artifacts", dict(artifact, id=aid, title=path, path=path, artifactKind=kind, contentHash=content_hash))
    # Separate targets allow warm-application B03 trials without reopening a
    # source already cached by the browser application.
    for index in range(1, 31):
        name = f"open-{index:02d}"
        content = short.replace(b"scale_short", f"scale_open_{index:02d}".encode())
        path = f"rtl/{name}.sv"
        (output / path).write_bytes(content)
        save("artifacts", dict(artifact, id=f"ART-SCALE-OPEN-{index:02d}", title=path,
             path=path, artifactKind="rtl", contentHash=hashlib.sha256(content).hexdigest()))

    anchor_template = template("anchors/ANC-SPEC-003-A.json")
    requirement_template = template("requirements/REQ-FIFO-003-A.json")
    trace_template = template("traces/TR-RTL-003-B.json")

    def anchor(aid, artifact_id, content_hash, line, text):
        return dict(anchor_template, id=aid, title=aid, artifact=artifact_id,
                    locator={"type": "range", "textHash": digest(text)},
                    snapshot={"contentHash": content_hash, "span": {
                        "startLine": line, "startColumn": 1, "endLine": line, "endColumn": len(text) + 1}})

    for i in range(requirements):
        rid, sid = f"REQ-SCALE-{i:06d}", f"ANC-SPEC-{i:06d}"
        save("anchors", anchor(sid, "ART-SCALE-SPEC", spec_hash, i + 1, spec_lines[i]))
        save("requirements", dict(requirement_template, id=rid, title=f"Signal {i:06d}",
             parent=None, statement=spec_lines[i], sourceAnchors=[sid],
             requiredRelations=["implemented_by"], applicability={"profiles": ["default"], "condition": "default"},
             acceptance=[{"id": "AC-01", "condition": "clk changes", "expected": "All five signals follow clk",
                          "timing": "combinational", "observables": [f"sig_{i * 5 + j:06d}" for j in range(5)],
                          "exceptions": []}]))
        for j in range(5):
            n = i * 5 + j
            aid, tid = f"ANC-RTL-{n:06d}", f"TR-SCALE-{i:06d}-{j}"
            save("anchors", anchor(aid, "ART-SCALE-RTL", rtl_hash, positions[n] + 2, f"wire sig_{n:06d} = clk;"))
            save("traces", dict(trace_template, id=tid, title=tid, **{"from": {"id": rid}},
                 to={"id": "ART-SCALE-RTL"}, anchors=[{"anchorId": aid, "role": "implementation", "order": 0}]))
    for folder in list(buffers):
        flush(folder)
    if benchmark_reviews or benchmark_all_links:
        # Seed synthetic review decisions for the selection benchmark only.
        # Use the loader's actual dependency digests, as production reviews do.
        sys.path.insert(0, str(ROOT))
        import model_loader
        model = model_loader.load(output, allow_bundles=True)
        if model.fatal:
            raise ValueError(f"Cannot prepare benchmark reviews: {model.diagnostics}")
        (output / ".sael/reviews").mkdir(exist_ok=True)
        profile_hash = model_loader.digest(model.profiles[model.profile])
        for i in range(requirements if benchmark_all_links else min(requirements, benchmark_review_count)):
            for j in range(5 if benchmark_all_links else 1):
                target = f"TR-SCALE-{i:06d}-{j}"
                if target not in model.valid_traces:
                    raise ValueError(f"Invalid benchmark trace: {target}")
                rid = f"REV-SCALE-{i:06d}-{j}" if benchmark_all_links else f"REV-SCALE-{i:06d}"
                save("reviews", dict(schemaVersion=1, id=rid, title="Synthetic benchmark review",
                    kind="Review", revision=1, lifecycle="reviewed", owner="benchmark-fixture",
                    reviewer="benchmark-fixture", reviewedAt="2026-01-01T00:00:00+00:00",
                    targetId=target, decision="approved", reason="Synthetic benchmark fixture",
                    previousReviewId=None, targetDigest=model.target_digest(target), profileDigest=profile_hash))
        flush("reviews")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--requirements", type=int, default=10_000)
    parser.add_argument("--rtl-lines", type=int, default=1_000_000)
    parser.add_argument("--short-lines", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bundle-size", type=int, default=0, help="Optional extension: records per bundle; 0 writes individual files")
    parser.add_argument("--benchmark-reviews", action="store_true", help="Seed synthetic reviews for browser selection benchmarks")
    parser.add_argument("--benchmark-review-count", type=int, default=32,
                        help="Number of approved scale requirements, including warmup selections")
    parser.add_argument("--benchmark-all-links", action="store_true",
                        help="Seed synthetic approvals for all five links per requirement")
    args = parser.parse_args()
    print(generate(args.output, args.requirements, args.rtl_lines, args.short_lines, args.seed,
                   args.bundle_size, args.benchmark_reviews, args.benchmark_review_count,
                   benchmark_all_links=args.benchmark_all_links))

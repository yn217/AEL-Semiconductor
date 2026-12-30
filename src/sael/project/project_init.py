"""Non-destructive project bootstrap. Only explicit ranges or REQ headings become drafts."""
import hashlib
import codecs
import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import model_loader as loader
from source_index import LIMIT, PAGE, open_source, version, Changed, IndexCancelled

DEMO_SPEC = """# SAEL demo

## REQ-GATE-001 Enable gate
When enable is high, dout follows din. Otherwise dout stays low.
"""
DEMO_RTL = """module sael_gate(input logic enable, din, output logic dout);
  assign dout = enable && din;
endmodule
"""


def selection(value):
    match = re.fullmatch(r"(REQ-[A-Z0-9][A-Z0-9_-]*):([1-9][0-9]*)(?::([1-9][0-9]*))?", value)
    if not match:
        raise ValueError("Expected REQ-ID:FIRST[:LAST] (inclusive, one-based)")
    return match[1], int(match[2]), int(match[3] or match[2])


def headings(path, cancel=None, *, stream=None):
    """Read just the first paragraph following each explicit ATX requirement heading."""
    pending = None
    first = fence = None
    def check_cancel():
        if cancel is not None and cancel.is_set():
            raise IndexCancelled("Markdown scan canceled")
    from contextlib import nullcontext
    with (nullcontext(stream) if stream is not None else path.open("rb")) as stream:
        n = 0
        while True:
            check_cancel()
            row = stream.readline(LIMIT + 1)
            if not row:
                break
            n += 1
            if len(row) > LIMIT:
                # Consume a long body line without retaining it. Heading and
                # fence lines still need a complete, unambiguous declaration.
                decoder = codecs.getincrementaldecoder("utf8")()
                text = decoder.decode(row, final=row.endswith(b"\n"))
                if text.lstrip().startswith(("#", "```", "~~~")):
                    raise ValueError("Markdown heading or fence exceeds 1 MiB")
                nonempty = bool(text.strip())
                while not row.endswith(b"\n"):
                    check_cancel()
                    row = stream.readline(64 * 1024)
                    part = decoder.decode(row, final=not row or row.endswith(b"\n"))
                    nonempty |= bool(part.strip())
                    if not row:
                        break
                text = "body" if nonempty else ""
            else:
                text = row.decode("utf8").strip()
            boundary = text.startswith(("#", "```", "~~~"))
            if pending and (boundary or not text and first):
                if not first:
                    raise ValueError("Empty requirement: " + pending[0])
                yield *pending, first, n-1
                first = pending = None
            if fence:
                if text.startswith(fence):
                    fence = None
            elif text.startswith(("```", "~~~")):
                fence = text[:3]
            elif match := re.fullmatch(r"#{1,6}\s+(REQ-[A-Z0-9][A-Z0-9_-]*)(?:[ :：]+(.*))?", text):
                pending = match[1], match[2] or match[1]
            elif pending and text and first is None:
                first = n
        if pending:
            if not first:
                raise ValueError("Empty requirement: " + pending[0])
            yield *pending, first, n


def record(kind, rid, **values):
    obj = dict(kind=kind, id=rid, schemaVersion=1, lifecycle="draft", owner="local", revision=1, **values)
    obj.setdefault("title", rid)
    loader.validate(obj)
    return obj


def encode(obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    if len(raw) > loader.SIDECAR_LIMIT:
        raise ValueError("Generated sidecar exceeds size limit")
    return raw


def anchor(rid, art, source, start, end):
    if not 1 <= start <= end or end-start >= PAGE:
        raise ValueError(f"Invalid range for {rid}, select 1..{PAGE} lines")
    if isinstance(source, str):
        rows = source.splitlines()[start-1:end]
    else:
        rows = source.read(start, end-start+1)
    if len(rows) != end-start+1 or not rows[0].strip() or not rows[-1].strip():
        raise ValueError(f"Out of range or blank boundary for {rid}")
    left = len(rows[0]) - len(rows[0].lstrip()) + 1
    right = len(rows[-1].rstrip()) + 1
    text = "\n".join(rows).strip()
    span = dict(startLine=start, endLine=end, startColumn=left, endColumn=right)
    return record("Anchor", rid, artifact=art["id"], anchorKind="range",
                  locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
                  snapshot=dict(contentHash=art["contentHash"], span=span)), text


def publish(root, files, sources):
    # All bytes are prepared before the first write. Publish the config last;
    # link() refuses existing destinations even if a concurrent init won.
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".sael-init-") as tmp:
        staged = {}
        for n, (name, raw) in enumerate(files.items()):
            temp = Path(tmp) / str(n)
            temp.write_bytes(raw)
            staged[name] = temp
        created = []
        try:
            for name, temp in staged.items():
                if name == "sael.project.yaml":
                    for src in sources:
                        if version(src.path.stat()) != src.stamp:
                            raise Changed
                dest = loader.safe_path(root, name)
                dest.parent.mkdir(exist_ok=True, parents=True)
                os.link(temp, dest)
                created.append((dest, temp))
        except BaseException:
            for dest, temp in reversed(created):
                if dest.exists() and not dest.is_symlink() and dest.samefile(temp):
                    dest.unlink()
            raise


def initialize(args):
    if args.project and args.root:
        raise ValueError("Choose --project or --root")
    requested = (args.root or args.project or Path.cwd()).absolute()
    root = loader.safe_path(Path(requested.anchor), requested.relative_to(requested.anchor).as_posix())
    if root.exists() and not root.is_dir():
        raise ValueError("Expected a project directory")
    if loader.safe_path(root, "sael.project.yaml").exists():
        raise ValueError("Project already exists")
    side = loader.safe_path(root, ".sael")
    if side.exists() and (not side.is_dir() or any(side.iterdir())):
        raise ValueError("Existing sidecars must be reviewed before initialization")
    profile = args.profile or "default"
    demo = args.spec is None and args.rtl is None
    if args.no_requirements and (demo or args.requirement or args.link):
        raise ValueError("--no-requirements requires custom sources and no requirement or link selections")
    files = {}
    if demo:
        if args.requirement or args.link or args.top:
            raise ValueError("Use --spec and --rtl with custom ranges or --top")
        spec, rtl = "specs/sael_gate.md", "rtl/sael_gate.sv"
        spec_source, rtl_source = DEMO_SPEC, DEMO_RTL
        files.update({spec: DEMO_SPEC.encode(), rtl: DEMO_RTL.encode()})
        requirements = [("REQ-GATE-001", "Enable gate", 4, 4)]
        links = [("REQ-GATE-001", 2, 2)]
    else:
        if not args.spec or not args.rtl:
            raise ValueError("--spec and --rtl must be supplied together")
        paths = [loader.safe_path(root, name) for name in (args.spec, args.rtl)]
        if not all(path.is_file() for path in paths):
            raise ValueError("Selected sources must be regular files under --root")
        if paths[0].suffix.lower() not in {".md", ".markdown"} or paths[1].suffix.lower() not in {".sv", ".v"}:
            raise ValueError("Expected Markdown and SystemVerilog/Verilog files")
        spec, rtl = (path.relative_to(root).as_posix() for path in paths)
        spec_source, rtl_source = map(open_source, paths)
        requirements = [(rid, rid, a, b) for rid, a, b in map(selection, args.requirement)]
        if not requirements and not args.no_requirements:
            requirements = list(headings(paths[0]))
        if not requirements and not args.no_requirements:
            raise ValueError("No REQ-ID headings. Select a paragraph with --requirement REQ-IP-001:START:END")
        links = list(map(selection, args.link))
    top = args.top or Path(rtl).stem
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top):
        raise ValueError("Specify a simple module name with --top")
    config = dict(schemaVersion=1, projectId="DEMO-GATE" if demo else "IP-" + top.upper().replace("$", "_"),
                  title=top, roots=dict(specs=[Path(spec).parent.as_posix()], rtl=[Path(rtl).parent.as_posix()],
                                        verif=["verif"], sidecar=".sael"),
                  ignore=[".sael-cache/**", ".git/**"], defaultProfile=profile,
                  profiles=[dict(id=profile, topModules=[top], orderedSources=[rtl], includeDirs=[],
                                 defines={}, parameterOverrides={}, languageMode="systemverilog", toolMode="generic")])
    loader.validate(config, project=True)

    def add(folder, obj):
        name = f".sael/{folder}/{obj['id']}.json"
        if name in files:
            raise ValueError("ID-001: duplicate ID " + obj["id"])
        files[name] = encode(obj)
        return obj

    def artifact(kind, path, src):
        checksum = hashlib.sha256(src.encode()).hexdigest() if demo else src.hash
        return add("artifacts", record("Artifact", "ART-" + kind.upper(), artifactKind=kind, path=path,
                                       profiles=[profile], contentHash=checksum, title=path))

    spec_art, rtl_art = artifact("spec", spec, spec_source), artifact("rtl", rtl, rtl_source)
    grouped = defaultdict(list)
    for rid, a, b in links:
        if (a, b) in grouped[rid]:
            raise ValueError(f"Duplicate RTL range for {rid}")
        grouped[rid].append((a, b))
    for rid, title, first, last in requirements:
        item, text = anchor("ANC-SPEC-" + rid, spec_art, spec_source, first, last)
        acceptance = dict(id="AC-01", condition="all input combinations" if demo else "TBD", expected=text,
                          timing="combinational" if demo else "TBD", observables=["dout" if demo else "TBD"],
                          exceptions=[] if demo else ["TBD"])
        add("requirements", record("Requirement", rid, title=title, statement=text, authority="source_document",
                                  parent=None, verificationScope="leaf", sourceAnchors=[item["id"]],
                                  applicability=dict(profiles=[profile], condition=profile),
                                  requiredRelations=["implemented_by", "verified_by"], acceptance=[acceptance]))
        add("anchors", item)
        refs = []
        for n, (a, b) in enumerate(grouped.pop(rid, [])):
            obj, _ = anchor(f"ANC-RTL-{rid}-{n+1}", rtl_art, rtl_source, a, b)
            add("anchors", obj)
            refs.append(dict(anchorId=obj["id"], role="implementation", order=n))
        if refs:
            add("traces", record("Trace", "TR-RTL-" + rid, relation="implemented_by",
                                to={"id": rtl_art["id"]}, anchors=refs, role="implementation",
                                rationale="Imported draft range; review required", scope=[profile],
                                origin="imported", **{"from": {"id": rid}}))
    if grouped:
        raise ValueError("Unknown requirement in --link: " + ", ".join(grouped))
    files["sael.project.yaml"] = encode(config)
    for name in files:
        if loader.safe_path(root, name).exists():
            raise ValueError(f"Refusing to overwrite {name}")
    if not args.dry_run:
        publish(root, files, [] if demo else [spec_source, rtl_source])
    return dict(root=str(root), projectId=config["projectId"], profileId=profile, dryRun=args.dry_run,
                sources=[spec, rtl], planned=list(files), requirements=[r[0] for r in requirements],
                rtlRanges=len(links), reviewState="draft", verification="not_run")

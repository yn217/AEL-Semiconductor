#!/usr/bin/env python3
"""Static, non-semantic specification audit (stdlib only)."""
import argparse
import hashlib
import json
import posixpath
import re
from pathlib import Path
from urllib.parse import unquote

LINK = re.compile(r'!?\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
SCHEMA_DIRS = ("schemas/", "api/")


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def pointer(obj, ref):
    if ref == "#":
        return obj
    if not ref.startswith("#/"):
        raise KeyError(ref)
    for part in unquote(ref[2:]).split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(obj, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", part):
                raise KeyError(part)
            obj = obj[int(part)]
        else:
            obj = obj[part]
    return obj


def all_refs(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "$ref":
                yield v
            else:
                yield from all_refs(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_refs(v)


def rename_refs(obj):
    if isinstance(obj, list):
        return [rename_refs(v) for v in obj]
    if isinstance(obj, dict):
        return {k: ("#/components/schemas/Comb_" + v[len("#/$defs/"):]
                   if k == "$ref" and isinstance(v, str) and v.startswith("#/$defs/")
                   else rename_refs(v)) for k, v in obj.items()}
    return obj


def kinds(schema):
    return [pointer(schema, alt["$ref"])["properties"]["kind"]["const"]
            for alt in schema["oneOf"]]


def audit(root, inventory):
    paths = set(inventory["paths"])
    sources = inventory["sourceBlobs"]
    expected = {p for p in paths if ((p.endswith(".md") and (p.startswith("docs/") or "/" not in p)) or
                p.startswith(SCHEMA_DIRS) and p.endswith(".json"))}
    if expected != set(sources):
        raise ValueError("source inventory does not cover declared paths")
    out = {"baseline": inventory["baseline"], "markdown": 0, "local": 0,
           "external": 0, "onlyFragment": 0, "broken": [], "refDocuments": 0,
           "refs": 0, "unresolved": [], "externalRefs": [], "sourceErrors": []}
    docs = {}
    for path, sha in sorted(sources.items()):
        try:
            raw = (root / path).read_bytes()
            if git_blob(raw) != sha:
                raise ValueError("Git blob hash mismatch")
            body = raw.decode("utf-8")
        except (OSError, ValueError) as err:
            out["sourceErrors"].append([path, str(err)])
            continue
        if path.endswith(".md"):
            out["markdown"] += 1
            for match in LINK.finditer(body):
                target = match.group(1)
                if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("//"):
                    out["external"] += 1
                    continue
                target = unquote(target.split("#", 1)[0].split("?", 1)[0])
                if not target:
                    out["onlyFragment"] += 1
                    continue
                out["local"] += 1
                dest = posixpath.normpath(posixpath.join(posixpath.dirname(path), target)) if not target.startswith("/") else posixpath.normpath(target[1:])
                if dest not in paths and dest != ".":
                    out["broken"].append([path, match.group(1), dest])
        else:
            out["refDocuments"] += 1
            try:
                docs[path] = json.loads(body)
            except ValueError as err:
                out["sourceErrors"].append([path, str(err)])
                continue
            for ref in all_refs(docs[path]):
                out["refs"] += 1
                if not isinstance(ref, str) or not ref.startswith("#"):
                    out["externalRefs"].append([path, ref])
                    continue
                try:
                    pointer(docs[path], ref)
                except (KeyError, TypeError, IndexError):
                    out["unresolved"].append([path, ref])
    if not out["sourceErrors"]:
        old, new = (docs["api/" + p] for p in
                    ("openapi.json", "combination-openapi-candidate.json"))
        out["legacyPaths"], out["candidatePaths"] = len(old["paths"]), len(new["paths"])
        out["changedLegacyPaths"] = [k for k, v in old["paths"].items() if new["paths"].get(k) != v]
        out["changedLegacyComponents"] = [f"{section}/{k}" for section, entries in old["components"].items()
                                          for k, v in entries.items()
                                          if new["components"].get(section, {}).get(k) != v]
        old_schema, new_schema = (docs["schemas/" + p] for p in
                                  ("record.schema.json", "combination-record-candidate.schema.json"))
        out["legacyKinds"], out["candidateKinds"] = kinds(old_schema), kinds(new_schema)
        out["kindOverlap"] = sorted(set(out["legacyKinds"]) & set(out["candidateKinds"]))
        out["mirroredDefinitions"] = len(new_schema["$defs"])
        out["changedMirroredDefinitions"] = [
            k for k, v in new_schema["$defs"].items()
            if new["components"]["schemas"].get("Comb_" + k) != rename_refs(v)]
    return out


def has_errors(result):
    return any(result.get(k) for k in ("broken", "unresolved", "externalRefs", "sourceErrors",
               "changedLegacyPaths", "changedLegacyComponents", "kindOverlap",
               "changedMirroredDefinitions"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="checkout of the pinned baseline")
    parser.add_argument("--inventory", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.root, json.loads(args.inventory.read_text(encoding="utf-8")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(has_errors(result))


if __name__ == "__main__":
    raise SystemExit(main())

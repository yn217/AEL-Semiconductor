"""Check examples/soc_eval/manifest.json (docs/99 8.2). Digests pin IP sources and oracle spec versions.

Not-implemented / not-run items are never reported as passed.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "examples" / "soc_eval" / "manifest.json"
DONE = {"pass", "passed", "implemented"}


def digest(path):
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def check(manifest, root=ROOT):
    out = []
    for key in ("fixtureId", "version", "stage", "profileRefs", "artifactDigests",
                "oracleRefs", "mutationRefs", "executionStatus"):
        if key not in manifest:
            out.append(("manifest.missing_field", key))
    for rel, want in (manifest.get("artifactDigests") or {}).items():
        p = Path(root) / rel
        if not p.is_file():
            out.append(("artifact.missing", rel))
        elif digest(p) != want:
            out.append(("artifact.digest_mismatch", rel))
    for o in manifest.get("oracleRefs") or []:
        if o.get("status") in DONE and not o.get("executionRef"):
            out.append(("oracle.unbacked_status", o.get("id")))
        for rel, want in (o.get("specDigests") or {}).items():
            p = Path(root) / rel
            if not p.is_file():
                out.append(("oracle.spec_missing", rel))
            elif digest(p) != want:
                out.append(("oracle.spec_digest_mismatch", rel))
    for m in manifest.get("mutationRefs") or []:
        if m.get("status") in DONE and not m.get("executionRef"):
            out.append(("mutation.unbacked_status", m.get("id")))
    if manifest.get("executionStatus") in DONE and not manifest.get("executionRefs"):
        out.append(("manifest.unbacked_execution", manifest.get("executionStatus")))
    return out


def main(argv):
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if "--update" in argv:
        for rel in m["artifactDigests"]:
            m["artifactDigests"][rel] = digest(ROOT / rel)
        for o in m["oracleRefs"]:
            for rel in o.get("specDigests", {}):
                o["specDigests"][rel] = digest(ROOT / rel)
        MANIFEST.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    findings = check(m)
    for f in findings:
        print("FINDING", *f)
    print("OK" if not findings else "FAIL")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

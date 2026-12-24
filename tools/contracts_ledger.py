"""DIR-05: ledger of the contracts/{schemas,api,db} move (old->new path, official/candidate, content hash).

Usage:
  python tools/contracts_ledger.py build [PRE_MOVE_REF]   # writes contracts/LEDGER.json (hashes taken from the ref)
  python tools/contracts_ledger.py check                  # verifies the ledger against the files on disk
"""
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "contracts", "LEDGER.json")
AREAS = ("schemas", "api", "db")


def sha256_text(raw):
    """Hash independent of checkout line endings (the repository stores LF)."""
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return sha256_text(f.read())


def status_of(name):
    return "candidate" if "candidate" in name.lower() else "official"


def legacy_to_new(ledger):
    return {e["legacy_path"]: e["path"] for e in ledger["entries"]}


def load(path=LEDGER):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def contract_files(root=ROOT):
    out = []
    for area in AREAS:
        base = os.path.join(root, "contracts", area)
        for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if os.path.isfile(os.path.join(base, name)):
                out.append("contracts/%s/%s" % (area, name))
    return out


def build(ref):
    commit = subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT).decode().strip()
    entries = []
    for path in contract_files():
        area, name = path.split("/")[1:]
        legacy = "%s/%s" % (area, name)
        old = subprocess.check_output(["git", "show", "%s:%s" % (commit, legacy)], cwd=ROOT)
        entries.append({
            "path": path,
            "legacy_path": legacy,
            "area": area,
            "status": status_of(name),
            "sha256": sha256_text(old),
        })
    return {
        "schema": "contracts-ledger/v1",
        "moved_from_commit": commit,
        "note": (
            "DIR-05: schemas/, api/, db/ の直下ファイルを contracts/<area>/ へ内容不変で移設した。"
            "sha256 は移設前コミットの blob の値で、現在のファイルと一致しなければならない。"
            "status は正式契約(official)と candidate の区別で、ファイル名の 'candidate' で決める"
            "（既存の命名規則。ディレクトリでは分けない）。docs/ の仕様正本は変更していないため、"
            "docs 内の旧パスへの相対リンクは legacy_path から本台帳で新パスへ解決する。"
        ),
        "summary": {
            "files": len(entries),
            "official": sum(1 for e in entries if e["status"] == "official"),
            "candidate": sum(1 for e in entries if e["status"] == "candidate"),
        },
        "entries": entries,
    }


def check(ledger_path=LEDGER, root=ROOT):
    ledger = load(ledger_path)
    errors = []
    entries = ledger["entries"]
    paths = [e["path"] for e in entries]
    if len(set(paths)) != len(paths):
        errors.append("path duplicated")
    if len({e["legacy_path"] for e in entries}) != len(entries):
        errors.append("legacy_path duplicated")
    on_disk = set(contract_files(root))
    if on_disk != set(paths):
        errors.append("ledger/disk mismatch: missing=%s extra=%s" % (
            sorted(set(paths) - on_disk)[:5], sorted(on_disk - set(paths))[:5]))
    for e in entries:
        if e["path"] != "contracts/" + e["legacy_path"] or e["legacy_path"].split("/")[0] != e["area"]:
            errors.append("path/legacy_path/area inconsistent: " + e["path"])
        if e["status"] != status_of(os.path.basename(e["path"])):
            errors.append("status inconsistent with name: " + e["path"])
        full = os.path.join(root, e["path"])
        if os.path.isfile(full) and sha256_file(full) != e["sha256"]:
            errors.append("content changed since move: " + e["path"])
        if os.path.exists(os.path.join(root, e["legacy_path"])):
            errors.append("legacy file still present: " + e["legacy_path"])
    return errors


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "build":
        led = build(sys.argv[2] if len(sys.argv) > 2 else "HEAD")
        with open(LEDGER, "w", encoding="utf-8", newline="\n") as f:
            json.dump(led, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(json.dumps(led["summary"]))
    else:
        errs = check()
        print("errors:", len(errs))
        for e in errs[:20]:
            print(" ", e)
        sys.exit(1 if errs else 0)

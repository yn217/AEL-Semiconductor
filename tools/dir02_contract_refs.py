"""Resolve legacy docs citations in immutable contract files to specification paths."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "inventory/dir02-contract-refs.json"
REF = re.compile(r"\bdocs/(\d{2,3})(?:-([A-Za-z0-9_.-]+\.md))?")
# Duplicate document numbers are disambiguated by the contract title or operation description.
REVIEWED = {
    ("contracts/api/openapi.json", "docs/37"): ("37-register-map-workbench.md", "getRegisterMapView"),
    ("contracts/schemas/datapath-numeric-candidate.schema.json", "docs/38"): ("38-datapath-numeric-contract.md", "datapath numeric"),
    ("contracts/schemas/register-map-candidate.schema.json", "docs/37"): ("37-register-map-workbench.md", "register map"),
}


def build(root=ROOT):
    moves = json.loads((root / "inventory/dir02-spec-moves.json").read_text(encoding="utf8"))["entries"]
    paths = {Path(e["old_path"]).name: e["new_path"] for e in moves}
    by_number = {}
    for name in sorted(paths):
        number = name.split("-", 1)[0]
        if number.isdigit():
            by_number.setdefault(number, []).append(name)
    contracts = json.loads((root / "contracts/LEDGER.json").read_text(encoding="utf8"))["entries"]
    rows = []
    for contract in sorted(contracts, key=lambda e: e["path"]):
        text = (root / contract["path"]).read_text(encoding="utf8")
        references = []
        for match in sorted(set(m.group(0) for m in REF.finditer(text))):
            parsed = REF.fullmatch(match)
            number, suffix = parsed.groups()
            names = by_number.get(number, [])
            if suffix:
                names = [n for n in names if n == number + "-" + suffix]
            reviewed = REVIEWED.get((contract["path"], match))
            if reviewed:
                name, evidence = reviewed
                if name not in names or evidence.lower() not in text.lower():
                    raise ValueError(f"Reviewed citation no longer matches: {contract['path']} {match}")
                references.append(dict(citation=match, candidates=[paths[name]], state="reviewed", evidence=evidence))
            else:
                references.append(dict(citation=match, candidates=[paths[n] for n in names],
                                       state="resolved" if len(names) == 1 else "ambiguous" if names else "unresolved"))
        if references:
            rows.append(dict(contract=contract["path"], references=references))
    return dict(schema="dir02-contract-refs/v1", note="Textual citations only; ambiguous references require review.", entries=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
    if args.write:
        OUTPUT.write_text(content, encoding="utf8", newline="\n")
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf8") != content:
        print("Contract citation crosswalk differs; review and run with --write.")
        return 1
    print("Contract citation crosswalk verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

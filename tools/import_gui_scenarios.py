"""Refresh the candidate scenario catalog from the project's #644 issue."""
import json
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[1]
body = json.loads(subprocess.check_output(["gh", "issue", "view", "644", "--json", "body"],
                                         cwd=root, encoding="utf-8"))["body"]
catalog = {}
for match in re.finditer(r"^## (SC-\d{2}) (.+)\n([\s\S]*?)(?=^## |\Z)", body, re.M):
    fields = {}
    for line in match[3].splitlines():
        if line.startswith("- ") and "：" in line:
            label, value = line[2:].split("：", 1)
            fields[label] = value
    catalog[match[1]] = dict(name=match[2], fields=fields)
if len(catalog) != 20:
    raise ValueError("expected 20 scenarios")
out = "// Candidate specification from project issue #644. Text is display data.\nexport const contracts="
out += json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
(root / "viewer/components/scenario-contracts.mjs").write_text(out, encoding="utf-8")

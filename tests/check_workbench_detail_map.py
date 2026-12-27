import json
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from tools.dir08_path_map import current_path, move_map

moves = move_map()
m = json.loads((root / "tests/contracts/workbench-detail-implementation-map.json").read_text(encoding="utf8"))
errs = []
if len(m["screens"]) != 12:
    errs.append("expected 12 screens (docs 67-78)")
for s in m["screens"]:
    doc = root / s["doc"]
    if not doc.exists():
        errs.append("missing doc " + s["doc"])
        continue
    text = doc.read_text(encoding="utf8")
    for i in s["requirementIds"]:
        if i not in text:
            errs.append("%s: id %s not in doc" % (s["doc"], i))
    paths = s["python"] + s["viewer"] + [t["path"] for t in s["tests"]]
    for p in paths:
        if not (root / current_path(p, moves)).exists():
            errs.append("missing file " + p)
print("\n".join(errs) or "workbench detail map ok")
sys.exit(1 if errs else 0)

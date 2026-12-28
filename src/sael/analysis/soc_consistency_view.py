"""Load optional, pinned SoC analysis candidates from a project."""
import json
from pathlib import Path

from sael.core.soc_consistency import analyze
from sael.analysis.soc_exploration import evaluate
from sael.source.model_loader import safe_path


def load_view(project, *, snapshot, profile):
    path = safe_path(Path(project), "analysis/soc-consistency.json")
    if not path.is_file():
        return dict(status="unknown", items=[], total=0, reason="no SoC candidate file")
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("SoC candidate file exceeds 8 MiB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError("cases must be a list")
    if (data.get("snapshotId"), data.get("profileId")) != (snapshot, profile):
        return dict(status="stale", items=[], total=0, reason="snapshot or profile mismatch")
    items = []
    seen = set()
    for case in data["cases"]:
        cid = case["id"]
        if cid in seen:
            raise ValueError("duplicate case id")
        seen.add(cid)
        contract = case["contract"]
        if contract.get("snapshotId") != snapshot or contract.get("profileRef") != profile:
            raise ValueError("contract identity mismatch")
        ctx = dict(case.get("ctx") or {}, snapshotId=snapshot)
        result = analyze(contract, ctx)
        plan = case.get("explorationContract")
        if plan is not None:
            if (plan.get("snapshotRef"), plan.get("profileRef")) != (snapshot, profile):
                raise ValueError("exploration identity mismatch")
            result["exploration"] = evaluate(plan, results=case.get("explorationResults"),
                                             exclusions=case.get("explorationExclusions"))
        anchors = case.get("anchors") or {}
        for finding in result["findings"]:
            refs = finding["sourceAnchors"]
            finding["sourceAnchors"] = [anchors[r] for r in refs if r in anchors
                                         and isinstance(anchors[r], dict) and anchors[r].get("anchorId") == r]
            finding.update(snapshot=snapshot, profile=profile,
                           hierarchyPath=case.get("hierarchyPaths", {}).get(finding["id"], []))
        items.append(dict(id=cid, profile=profile, result=result))
    return dict(status="available", items=items, total=len(items))

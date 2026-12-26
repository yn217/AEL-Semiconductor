"""Inventory SEC-028..036 integration points without claiming acceptance PASS."""
import argparse
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = {
    "028": ("change_workbench", "run_workbench.py", "change-", "sec-028-change.md"),
    "029": ("evaluation_workbench", "run_workbench.py", "eval-", "sec-029-evaluation.md"),
    "030": ("golden_workbench", "run_workbench.py", "golden-", "sec-030-golden.md"),
    "031": ("mutation_workbench", "run_workbench.py", "mutation-", "sec-031-mutation.md"),
    "032": ("coverage_dashboard", "src/sael/server/app.py", "/api/v1/coverage-dashboard", None),
    "033": ("source_map_projection", "src/sael/server/app.py", "/api/v1/source-coverage-map", "source-coverage-2026-12-26.json"),
    "034": ("human_review_store", "src/sael/server/app.py", "/api/v1/human-review-action", None),
    "035": ("ai_session_exchange", "run_workbench.py", "exchange-", None),
    "036": ("sec036_benchmark", None, None, None),
}


def inspect(root=ROOT):
    root = Path(root)
    imports = {}
    for path in (root / "tests").glob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            names = ([a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else
                     [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module else [])
            for name in names:
                imports.setdefault(name, set()).add(path.relative_to(root).as_posix())
    out = {}
    for number, (module, route, marker, evidence) in CONTRACTS.items():
        path = root / (module + ".py")
        route_path = root / route if route else None
        route_text = route_path.read_text(encoding="utf-8-sig") if route_path and route_path.exists() else ""
        ui = []
        for p in (root / "viewer/services").glob("*.mjs"):
            if marker and marker in p.read_text(encoding="utf-8-sig"):
                ui.append(p.relative_to(root).as_posix())
        out["SEC-" + number] = dict(modulePresent=path.is_file(),
            dispatchReferenced=bool(marker and marker in route_text), dispatch=route,
            uiReferences=sorted(ui), directTestReferences=sorted(imports.get(module, ())),
            historicalEvidencePresent=bool(evidence and (root / "docs/benchmarks" / evidence).is_file()),
            acceptance="NOT_EVALUATED")
    return dict(scope="static references only; runtime, provenance and acceptance require separate evidence", sections=out)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(inspect(), ensure_ascii=False, indent=2))

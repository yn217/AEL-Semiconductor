"""Build a static SEC code/test evidence inventory. Does not execute tests."""
import ast
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MODULES = [
    "source_inventory document_source", "document_structure source_inventory", "source_identity source_diff",
    "source_coverage_ledger source_coverage_store", "extraction_perspectives", "ip_perspective_packs",
    "requirement_atoms atomic_workbench", "requirement_origin negative_decision",
    "ai_task_planner planner_workbench", "planner_budget token_budget", "run_ledger run_workbench",
    "output_completeness", "ai_structured_output ai_structured_output_store", "evidence_workbench source_evidence_links",
    "negative_workbench negative_decision", "pass_workbench analysis_pass", "interpretation_compare extraction_compare",
    "review_workbench gap_workbench", "reference_workbench reference_resolution", "semantic_graph_workbench semantic_graph",
    "combination_workbench condition_combination", "sequence_workbench sequence_plan", "formal_workbench formal_solver",
    "finding_workbench implicit_gap", "coverage_workbench coverage_sources", "completion_workbench completion_gate",
    "retry_workbench requeue_scheduler", "change_workbench change_impact", "evaluation_workbench ai_quality_eval",
    "golden_workbench golden_dataset", "mutation_workbench structured_mutation", "coverage_dashboard coverage_report",
    "source_map_projection source_coverage_map", "human_review_store human_review", "ai_session_exchange run_workbench",
    "sec036_benchmark performance_scale",
]
GAPS = {
    1: "全形式の中断・再開と原本サイズ上限の受入実測は未確認。",
    2: "全形式の図表・脚注・未認識領域の抽出精度は未確認。",
    3: "移動・分割・統合時の曖昧対応と承認継承の受入は未確認。",
    25: "階層 union と大規模差分集計の実データ照合は未確認。",
    32: "階層比較、保存ビュー、全証跡遷移と AI 品質タブが未実装。",
    33: "PDF/DOCX 原本 overlay と全レイヤーの実データ接続が未実装。",
    34: "本人認証、バルク操作、Gate 連携が未実装。",
    35: "CLI 自動実行、OS 隔離と利用制限の実機確認が未実施。",
    36: "合成索引ベンチ以外の実原本・UI・RSS・p95 は未測定。",
}


def symbols(path):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    return [f"{n.name}:L{n.lineno}" for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.name.startswith("_")]


def main():
    tests = {}
    for path in (ROOT / "tests").glob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        imports = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import): imports.update(a.name.split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom) and n.module: imports.add(n.module.split(".")[0])
        for name in imports: tests.setdefault(name, []).append(path.relative_to(ROOT).as_posix())
    head = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    lines = ["# SEC 実装照合", "", f"調査基準 HEAD `{head}`。静的な入口と試験参照の棚卸しです。",
             "試験ファイルの存在は合格を意味しません。要求単位の受入確認は未実施です。",
             "詳細な過去の調査と受入条件は #634〜642、#598〜633 を参照してください。", ""]
    for number, modules in enumerate(MODULES, 1):
        lines += [f"## SEC-{number:03}", "", "状態: PARTIAL / 受入未確認", ""]
        for module in modules.split():
            path = ROOT / (module + ".py")
            if not path.exists():
                lines.append(f"- `{module}.py` 未確認")
                continue
            public = ", ".join(symbols(path)[:12])
            refs = ", ".join("`" + t + "`" for t in sorted(tests.get(module, []))[:5]) or "直接 import する試験は未検出"
            lines.append(f"- `{module}.py` — {public}。試験参照: {refs}")
        lines += ["", "残確認: " + GAPS.get(number, "元 Issue の受入条件と実行証跡の照合が必要。"), ""]
    (ROOT / "docs" / "sec-implementation-audit.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
